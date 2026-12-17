"""Offline conditional flow-matching prototype for scripted rigid-pusher demonstrations."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn


PROTOCOL = "srtp-offline-flow-matching-v1"
SPLITS = {"train": tuple(range(110, 116)), "validation": (120, 121), "test": (130, 131)}
TASKS = ("T1", "T2")
CHANNELS = ("body_vx_m_s", "body_vy_m_s", "body_yaw_deg_s")
FEATURES = ("base_x_m", "base_y_m", "base_sin_yaw", "base_cos_yaw", "object_x_m",
            "object_y_m", "object_sin_yaw", "object_cos_yaw", *CHANNELS,
            "goal_dx_m", "goal_dy_m", "previous_vx_m_s", "previous_vy_m_s",
            "previous_yaw_deg_s")
HORIZON = 4
FLOW_STEPS = 16
MODEL_SEED = 820
WIDTH = 96
UPDATE_COUNT = 1500
ACTION_SCALE_FLOOR = np.float32([.003, .003, .7])


def write_json(path, payload):
    with path.open("x", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def collect(output):
    from .push_tasks import POLICY, PROTOCOL as DEMO_PROTOCOL, run_case, recheck_case

    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    for split, seeds in SPLITS.items():
        for task in TASKS:
            for seed in seeds:
                key = f"{task.lower()}-seed-{seed}"
                report = run_case(task, output / key, seed=seed, tool="plate")
                if recheck_case(output / key) != report["metrics"]:
                    raise RuntimeError(f"{key}: demonstration metrics do not reproduce")
                rows.append({"id": key, "task": task, "seed": seed, "split": split,
                             "frames": report["frames"], "upstream_step_s":
                             report["metrics"]["timing"]["physics_timestep_s"],
                             "scripted_demo_task_passed": report["metrics"]["passed"],
                             "report_sha256": digest(output / key / "report.json")})
                print(f"{key}: {report['frames']} frames, scripted pass={report['metrics']['passed']}",
                      flush=True)
    write_json(output / "manifest.json", {"protocol": PROTOCOL, "origin": "MuJoCo scripted rigid plate",
                                         "demo_protocol": DEMO_PROTOCOL, "controller": POLICY,
                                         "episodes": rows})


def windows(states, actions, object_quat, goal, horizon=HORIZON):
    """Build examples from one episode only; the final observation has no follow-on action."""
    states, actions, object_quat = (np.asarray(v, dtype=np.float32)
                                    for v in (states, actions, object_quat))
    goal = np.asarray(goal, dtype=np.float32)
    n = len(states)
    if not isinstance(horizon, int) or not 1 <= horizon < n:
        raise ValueError("Invalid horizon for the episode")
    if any(v.shape != shape for v, shape in ((states, (n, 15)), (actions, (n, 9)),
                                              (object_quat, (n, 4)), (goal, (2,)))):
        raise ValueError("Invalid states, actions, quaternions or goal shape")
    if not all(np.isfinite(v).all() for v in (states, actions, object_quat, goal)):
        raise ValueError("Episode contains non-finite data")
    yaw = states[:, 8]
    w, x, y, z = object_quat.T
    oy = np.arctan2(2 * (w*z + x*y), 1 - 2 * (y*y + z*z))
    base_actions = actions[:, 6:]
    prev = np.concatenate((np.zeros((1, 3), dtype=np.float32), base_actions[:-1]))
    obs = np.column_stack((states[:, 6:8], np.sin(yaw), np.cos(yaw), states[:, 9:11],
                           np.sin(oy), np.cos(oy), states[:, 12:15],
                           goal - states[:, 9:11], prev)).astype(np.float32, copy=False)
    start = np.arange(n - horizon)
    return obs[start], base_actions[start[:, None] + np.arange(horizon)]


def dataset(root):
    from .push_tasks import POLICY, PROTOCOL as DEMO_PROTOCOL

    root = Path(root)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    expected = {(split, task, seed) for split, seeds in SPLITS.items() for task in TASKS for seed in seeds}
    rows = manifest["episodes"]
    if (manifest["protocol"] != PROTOCOL or manifest["demo_protocol"] != DEMO_PROTOCOL
            or manifest["controller"] != POLICY or len(rows) != len(expected)
            or {(row["split"], row["task"], row["seed"]) for row in rows} != expected):
        raise ValueError("Not the registered whole-episode split")
    data = {key: [] for key in SPLITS}
    array_hashes = set()
    for row in rows:
        key = f"{row['task'].lower()}-seed-{row['seed']}"
        if row["id"] != key:
            raise ValueError("Unexpected episode ID")
        folder = root / key
        report_path = folder / "report.json"
        if digest(report_path) != row["report_sha256"]:
            raise ValueError(f"{key}: modified report")
        report = json.loads(report_path.read_text(encoding="utf-8"))
        raw_path = folder / "telemetry.npz"
        if (report["controller"] != POLICY or report["seed"] != row["seed"]
                or report["task"]["key"] != row["task"] or report["tool"]["name"] != "plate"
                or digest(raw_path) != report["assets_sha256"]["telemetry.npz"]):
            raise ValueError(f"{key}: inconsistent provenance")
        with np.load(raw_path, allow_pickle=False) as d:
            sample_id = hashlib.sha256()
            for key_for_hash in ("states", "actions", "object_quat"):
                sample_id.update(np.ascontiguousarray(d[key_for_hash]).tobytes())
            h = sample_id.hexdigest()
            times = d["timestamps"]
            if (times.shape != (row["frames"],) or times[0] != 0
                    or not np.isfinite(times).all() or np.any(np.diff(times) <= 0)
                    or np.max(np.abs(times - np.arange(len(times)) / 30)) > row["upstream_step_s"]):
                raise ValueError(f"{key}: invalid or unsynchronized timestamps")
            if h in array_hashes or len(d["states"]) != row["frames"]:
                raise ValueError("Duplicate demonstration or unexpected frame count")
            array_hashes.add(h)
            obs, acts = windows(d["states"], d["actions"], d["object_quat"], d["reference_xy"][-1])
        data[row["split"]].append((key, obs, acts))
    return data


def path_target(noise, target, time):
    """Linear conditional probability path, a_t=(1−t)noise+t*target."""
    return (1 - time) * noise + time * target, target - noise


def heun(field, x0, condition, steps):
    """Explicit trapezoid integration from t=0 to t=1; never fed observed actions."""
    if not isinstance(steps, int) or steps < 1:
        raise ValueError("steps must be a positive integer")
    x = x0
    dt = 1.0 / steps
    for k in range(steps):
        t = x.new_full((len(x), 1), k * dt)
        first = field(x, condition, t)
        second = field(x + dt * first, condition, t + dt)
        x = x + .5 * dt * (first + second)
    return x


class Model(nn.Module):
    def __init__(self, is_flow):
        super().__init__()
        d = HORIZON * len(CHANNELS)
        self.net = nn.Sequential(nn.Linear(len(FEATURES) + (d + 1 if is_flow else 0), WIDTH),
                                 nn.SiLU(), nn.Linear(WIDTH, WIDTH), nn.SiLU(), nn.Linear(WIDTH, d))
        self.is_flow = is_flow

    def forward(self, condition):
        return self.net(condition)

    def field(self, x, condition, t):
        return self.net(torch.cat((x, condition, t), dim=1))


def concat(group):
    return tuple(np.concatenate([item[i] for item in group]) for i in (1, 2))


def normalizers(obs, acts):
    aa = acts.reshape(-1, len(CHANNELS))
    return (obs.mean(0), np.maximum(obs.std(0), 1e-4), aa.mean(0),
            np.maximum(aa.std(0), ACTION_SCALE_FLOOR))


def fit(is_flow, condition, actions):
    torch.manual_seed(MODEL_SEED)
    rng = torch.Generator().manual_seed(MODEL_SEED + 1)
    model = Model(is_flow)
    opt = torch.optim.AdamW(model.parameters(), lr=.001, weight_decay=.001)
    for step in range(UPDATE_COUNT):
        idx = torch.randint(len(condition), (128,), generator=rng)
        obs, target = condition[idx], actions[idx]
        if is_flow:
            t = torch.rand((len(idx), 1), generator=rng)
            noise = torch.randn(target.shape, generator=rng)
            xt, velocity = path_target(noise, target, t)
            y = model.field(xt, obs, t)
        else:
            velocity, y = target, model(obs)
        loss = (y - velocity).square().mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
    return model.eval()


def save_models(path, flow, bc, norms):
    with path.open("xb") as f:
        np.savez_compressed(f, **{f"norm_{i}": v for i, v in enumerate(norms)},
                            **{f"{name}_{k}": z.detach().cpu().numpy()
                               for name, model in (("flow", flow), ("bc", bc))
                               for k, z in model.state_dict().items()})


def load_models(path):
    with np.load(path, allow_pickle=False) as d:
        models = [Model(True), Model(False)]
        expected = {f"norm_{i}" for i in range(4)}
        for name, m in zip(("flow", "bc"), models):
            expected |= {f"{name}_{k}" for k in m.state_dict()}
            m.load_state_dict({k: torch.from_numpy(d[f"{name}_{k}"]) for k in m.state_dict()})
        if set(d.files) != expected:
            raise ValueError("Unexpected checkpoint keys")
        norm = tuple(d[f"norm_{i}"] for i in range(4))
    if (tuple(i.shape for i in norm) != ((len(FEATURES),), (len(FEATURES),), (3,), (3,))
            or not all(np.isfinite(i).all() for i in norm) or np.any(norm[1] <= 0)
            or np.any(norm[3] <= 0)):
        raise ValueError("Invalid checkpoint normalizers")
    return (*[m.eval() for m in models], norm)


@torch.inference_mode()
def predictions(flow, bc, norm, obs, *, eval_seed=1920):
    obs_mu, obs_sc, act_mu, act_sc = norm
    cond = torch.from_numpy((obs - obs_mu) / obs_sc)
    rng = torch.Generator().manual_seed(eval_seed)
    draws = torch.randn((4, len(cond), HORIZON * len(CHANNELS)), generator=rng)
    outs = torch.stack([heun(flow.field, d, cond, FLOW_STEPS) for d in draws]).numpy()
    def scale(a):
        return a.reshape(-1, HORIZON, len(CHANNELS)) * act_sc + act_mu
    return {"bc": scale(bc(cond).numpy()), "flow_draw1": scale(outs[0]),
            "flow_mean_of_4": scale(outs.mean(axis=0))}


def measures(pred, target, scale):
    err = pred - target
    active = np.max(np.abs(target[:, 0]), axis=1) > 1e-7
    result = {
        "rmse": {c: float(v) for c, v in zip(CHANNELS, np.sqrt(np.mean(err**2, axis=(0, 1))))},
        "scaled_rmse": float(np.sqrt(np.mean((err / scale)**2))),
        "first_action_scaled_rmse": float(np.sqrt(np.mean((err[:, 0] / scale)**2))),
        "windows": len(target),
    }
    for key, mask in (("active", active), ("zero_command", ~active)):
        result[f"{key}_first_action_scaled_rmse"] = (
            float(np.sqrt(np.mean((err[mask, 0] / scale)**2))) if mask.any() else None)
        result[f"{key}_first_action_windows"] = int(mask.sum())
    return result


def score(data, flow, bc, norm):
    result = {}
    for split, group in data.items():
        obs, target = concat(group)
        estimates = predictions(flow, bc, norm, obs)
        offset = 0
        by_episode = {}
        for key, _, expected in group:
            by_episode[key] = {name: measures(pred[offset:offset + len(expected)], expected, norm[3])
                               for name, pred in estimates.items()}
            offset += len(expected)
        result[split] = {"pooled": {name: measures(pred, target, norm[3])
                                    for name, pred in estimates.items()}, "by_episode": by_episode,
                         "macro_episode_scaled_rmse": {
                             key: float(np.mean([e[key]["scaled_rmse"] for e in by_episode.values()]))
                             for key in estimates}}
    return result


def experiment(input_dir, output):
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    groups = dataset(input_dir)
    states, action = concat(groups["train"])
    norm = normalizers(states, action)
    mu, scale, a_mu, a_scale = norm
    cond = torch.from_numpy((states - mu) / scale)
    targets = torch.from_numpy(((action - a_mu) / a_scale).reshape(len(action), -1))
    flow, bc = (fit(is_flow, cond, targets) for is_flow in (True, False))
    checkpoint = output / "cpu-models.npz"
    save_models(checkpoint, flow, bc, norm)
    new_f, new_b, new_n = load_models(checkpoint)
    observation, _ = concat(groups["test"])
    before = predictions(flow, bc, norm, observation)
    after = predictions(new_f, new_b, new_n, observation)
    errors = {k: float(np.max(np.abs(before[k] - after[k]))) for k in before}
    if any(errors.values()):
        raise ValueError("Reload altered predictions")
    result = {"protocol": PROTOCOL, "scope": "offline scripted-demonstration action prediction only",
              "test_action_executed": False, "cpu": True, "model_seed": MODEL_SEED,
              "update_count_per_model": UPDATE_COUNT, "flow_heun_steps": FLOW_STEPS,
              "conditioning": FEATURES, "action_channels": CHANNELS, "horizon": HORIZON,
              "flow_draws": 4, "bc_forward_passes": 1, "numpy": np.__version__,
              "torch": str(torch.__version__), "metadata_sha256": digest(Path(input_dir) / "manifest.json"),
              "checkpoint_sha256": digest(checkpoint), "reload_max_abs": errors,
              "metrics": score(groups, new_f, new_b, new_n)}
    write_json(output / "offline-results.json", result)
    return result


def recheck(input_dir, output):
    """Recompute saved metrics from the separately hashed evidence and checkpoint."""
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    output = Path(output)
    previous = json.loads((output / "offline-results.json").read_text(encoding="utf-8"))
    checkpoint = output / "cpu-models.npz"
    if (previous["protocol"] != PROTOCOL or digest(checkpoint) != previous["checkpoint_sha256"]
            or digest(Path(input_dir) / "manifest.json") != previous["metadata_sha256"]):
        raise ValueError("Offline report, model and data must come from the same run")
    flow, bc, norm = load_models(checkpoint)
    if score(dataset(input_dir), flow, bc, norm) != previous["metrics"]:
        raise ValueError("Offline report metrics do not reproduce")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    c = subs.add_parser("collect")
    c.add_argument("output", type=Path)
    t = subs.add_parser("fit")
    t.add_argument("input", type=Path)
    t.add_argument("output", type=Path)
    v = subs.add_parser("recheck")
    v.add_argument("input", type=Path)
    v.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "collect":
        collect(args.output)
    elif args.command == "recheck":
        recheck(args.input, args.output)
        print("Offline metrics reproduced from archived inputs and model")
    else:
        result = experiment(args.input, args.output)
        print(json.dumps(result["metrics"]["test"]["pooled"], indent=2))


if __name__ == "__main__":
    main()
