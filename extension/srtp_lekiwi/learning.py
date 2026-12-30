"""Local state-based behavior cloning; no model downloads or uploads."""
import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn

from .data import trajectory_tool
from .review_batch import grouped_validation, reviewed_records, supervision_mask

JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper"]
STATE_NAMES = [f"arm_{j}_deg" for j in JOINTS] + [
    "base_x", "base_y", "base_yaw", "object_x", "object_y", "object_z",
    "base_xvel", "base_yvel", "base_thetavel",
]
ACTION_NAMES = [f"arm_{j}_target_deg" for j in JOINTS] + [
    "base_xvel", "base_yvel", "base_thetavel",
]


FEATURES = "base-relative-xy-v1"
# Degrees, metres, radians, m/s and degrees/s in STATE_NAMES order.
MIN_SCALE = [1.] * 6 + [.03, .02, .05, .03, .01, .01, .02, .02, 2.]


def state_features(state, version):
    if version == "raw":
        return state
    if version != FEATURES:
        raise ValueError(f"Unsupported BC feature version: {version}")
    # Keep the raw trajectory schema. Express object XY in the robot frame.
    result = state.clone()
    dx, dy = (state[..., 9:11] - state[..., 6:8]).unbind(-1)
    c, s = state[..., 8].cos(), state[..., 8].sin()
    result[..., 9] = c * dx + s * dy
    result[..., 10] = -s * dx + c * dy
    return result


def normalize_state(state, checkpoint):
    version = checkpoint.get("features", "raw")
    values = state_features(state, version)
    z = (values - checkpoint["state_mean"]) / checkpoint["state_std"]
    return z if version == "raw" else z.clamp(-5., 5.)


def make_model(width=64):
    return nn.Sequential(nn.Linear(15, width), nn.ReLU(), nn.Linear(width, width),
                         nn.ReLU(), nn.Linear(width, 9))


def train(dataset, output_dir, *, device="cuda", steps=200, batch_size=128, width=64, seed=0):
    """Train, save and reload a small BC model; return JSON-compatible metrics."""
    started = time.perf_counter()
    if min(steps, batch_size, width) < 1:
        raise ValueError("steps, batch_size and width must be positive")
    sidecar = Path(dataset).with_suffix(".json")
    info = json.loads(sidecar.read_text(encoding="utf-8")) if sidecar.exists() else {}
    target = torch.device(device)
    if target.type not in {"cuda", "cpu"}:
        raise ValueError("device must be cpu, cuda or cuda:<index>")
    if target.type == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA is unavailable in PyTorch; fix the GPU environment or explicitly use --device cpu")
    # Allocation and synchronization prove execution, rather than trusting device discovery.
    if target.type == "cuda":
        probe = torch.ones(1, device=target) * 2
        torch.cuda.synchronize(target)
        if probe.item() != 2:
            raise RuntimeError("CUDA arithmetic probe failed")
    with np.load(dataset, allow_pickle=False) as archive:
        tool = trajectory_tool(info, archive)
        arrays = {key: archive[key] for key in ("states", "actions", "timestamps", "episode_index")}
        if "object_quat" in archive:
            arrays["object_quat"] = archive["object_quat"]
    records = reviewed_records(dataset, info, arrays, tool)
    states, actions = arrays["states"], arrays["actions"]
    n = len(states)
    if states.shape != (n, 15) or actions.shape != (n, 9) or n == 0:
        raise ValueError("Expected nonempty states[N,15] and actions[N,9]")
    for key, value in arrays.items():
        if not np.issubdtype(value.dtype, np.number) or not np.isfinite(value).all():
            raise ValueError(f"{key} must contain finite numeric values")
    episodes, timestamps = arrays["episode_index"], arrays["timestamps"]
    if episodes.shape != (n,) or timestamps.shape != (n,) or not np.equal(episodes, np.floor(episodes)).all():
        raise ValueError("Expected timestamps[N] and integer episode_index[N]")
    if "object_quat" in arrays and arrays["object_quat"].shape != (n, 4):
        raise ValueError("Expected object_quat[N,4]")
    eligible = supervision_mask(arrays, records, info)
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    weights_path, metrics_path = destination / "bc_model.pt", destination / "training_metrics.json"
    if weights_path.exists() or metrics_path.exists():
        raise FileExistsError("Output model or metrics already exists; choose a fresh output directory")
    rng = np.random.default_rng(seed)
    torch.manual_seed(seed)
    unique, held_out, groups = grouped_validation(arrays, records, rng)
    validation_mask = eligible & np.isin(episodes, held_out)
    train_indices = np.flatnonzero(eligible & ~validation_mask)
    x = torch.as_tensor(states, dtype=torch.float32)
    y = torch.as_tensor(actions, dtype=torch.float32)
    if not torch.isfinite(x).all() or not torch.isfinite(y).all():
        raise ValueError("states/actions overflow float32")
    features = state_features(x[train_indices], FEATURES)
    x_mean, y_mean = features.mean(0), y[train_indices].mean(0)
    x_std = features.std(0, unbiased=False).maximum(x.new_tensor(MIN_SCALE))
    y_std = y[train_indices].std(0, unbiased=False).clamp_min(1e-6)
    transform = dict(features=FEATURES, state_mean=x_mean, state_std=x_std)
    normalized_x, normalized_y = normalize_state(x, transform), (y - y_mean) / y_std
    model = make_model(width).to(target)
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3)

    def evaluate(indices):
        total = 0.0
        with torch.inference_mode():
            for start in range(0, len(indices), batch_size):
                index = indices[start:start + batch_size]
                prediction = model(normalized_x[index].to(target))
                error = prediction - normalized_y[index].to(target)
                total += error.square().sum().item()
        return total / (len(indices) * 9)

    initial_loss = evaluate(train_indices)
    model.train()
    for _ in range(steps):
        index = rng.choice(train_indices, size=batch_size, replace=True)
        prediction = model(normalized_x[index].to(target))
        loss = nn.functional.mse_loss(prediction, normalized_y[index].to(target))
        if not torch.isfinite(loss):
            raise RuntimeError("Training produced nonfinite loss")
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()
    model.eval()
    train_loss = evaluate(train_indices)
    val_loss = evaluate(np.flatnonzero(validation_mask)) if validation_mask.any() else None
    checkpoint = {"state_dict": {k: v.cpu() for k, v in model.state_dict().items()},
                  "width": width, "tool": tool, **transform,
                  "action_mean": y_mean, "action_std": y_std,
                  "state_names": STATE_NAMES, "action_names": ACTION_NAMES, "seed": seed}
    torch.save(checkpoint, weights_path)
    saved = torch.load(weights_path, map_location="cpu", weights_only=True)
    if saved["tool"] != tool:
        raise ValueError("Reloaded BC tool differs from training dataset")
    reloaded = make_model(saved["width"]).to(target)
    reloaded.load_state_dict(saved["state_dict"])
    reloaded.eval()
    sample = x[:min(n, batch_size)]
    with torch.inference_mode():
        before = model(normalized_x[:len(sample)].to(target)).cpu() * y_std + y_mean
        after = reloaded(normalize_state(sample, saved).to(target)).cpu()
        after = after * saved["action_std"] + saved["action_mean"]
    torch.testing.assert_close(before, after, rtol=1e-5, atol=1e-6)
    if target.type == "cuda":
        torch.cuda.synchronize(target)
    result = {"dataset": str(Path(dataset).resolve()), "model": str(weights_path.resolve()),
              "status": "holdout" if len(held_out) else "training-only", "device": str(target),
              "gpu_verified": target.type == "cuda", "gpu": torch.cuda.get_device_name(target) if target.type == "cuda" else None,
              "torch_version": str(torch.__version__), "cuda_version": torch.version.cuda,
              "features": FEATURES, "tool": tool, "steps": steps, "batch_size": batch_size, "width": width, "seed": seed,
              "train_frames": len(train_indices), "validation_frames": int(validation_mask.sum()),
              "train_episodes": np.setdiff1d(unique, held_out).tolist(), "validation_episodes": held_out.tolist(),
              "reviewed_sources_verified": records is not None,
              "excluded_stop_frames": int((~eligible).sum()),
              "initial_groups": dict(zip(map(str, unique), groups.tolist())),
              "initial_train_normalized_mse": initial_loss, "train_normalized_mse": train_loss,
              "validation_normalized_mse": val_loss, "reload_max_abs_error": (before - after).abs().max().item(),
              "reload_verified": True, "elapsed_seconds": time.perf_counter() - started}
    metrics_path.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset")
    parser.add_argument("output_dir")
    parser.add_argument("--device", default="cuda")
    for key, default in (("steps", 200), ("batch-size", 128), ("width", 64), ("seed", 0)):
        parser.add_argument(f"--{key}", type=int, default=default)
    print(json.dumps(train(**vars(parser.parse_args())), indent=2))


if __name__ == "__main__":
    main()
