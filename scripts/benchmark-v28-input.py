"""Measure an isolated V28 Edge/WSL instance using one Windows monotonic clock.

Input sequence shared with the native prototype: 40 alternating W/S presses,
180 ms held, 220 ms released. This observes the viewer timeline, not pixels or
monitor presentation. No recording is started and no existing desk is contacted.
"""
import argparse
import asyncio
from contextlib import nullcontext
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from urllib.request import ProxyHandler, build_opener


COUNT = 40
HOLD_MS = 180
RELEASE_MS = 220
BASELINE = "fd13db7"


def input_sequence():
    return [dict(index=i, key="w" if i % 2 == 0 else "s",
                 code="KeyW" if i % 2 == 0 else "KeyS",
                 hold_ms=HOLD_MS, release_ms=RELEASE_MS) for i in range(COUNT)]


def summary(values):
    values = sorted(values)
    return dict(count=len(values), median_ms=values[len(values) // 2],
                p95_ms=values[math.ceil(len(values) * .95) - 1], max_ms=values[-1])


async def measure(desk, base, headed):
    from playwright.async_api import async_playwright

    opener = build_opener(ProxyHandler({}))

    def state():
        with opener.open(base + "/api/live", timeout=3) as response:
            return json.load(response)

    displays, commands, samples = [], [], []
    running = True
    errors = []

    def observe_commands():
        last = None
        while running:
            worker = desk.live
            if worker:
                with worker.changed:
                    worker.changed.wait(timeout=.01)
                    current = dict(worker.state or {})
                applied = current.get("applied_input")
                if applied and applied != last:
                    commands.append(dict(at_ns=time.perf_counter_ns(), **applied))
                    last = applied

    observer = threading.Thread(target=observe_commands, daemon=True)
    observer.start()
    browser = None
    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                channel="msedge", headless=not headed, args=["--enable-unsafe-webgpu"])
            page = await browser.new_page(viewport={"width": 1320, "height": 910})
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.expose_binding("v28Timeline", lambda source, item:
                                      displays.append(dict(at_ns=time.perf_counter_ns(), **item)))
            await page.add_init_script("""if(self===top){addEventListener('message',e=>{
              if(e.data?.srtpPreview && Number.isFinite(e.data.frame))
                window.v28Timeline({frame:e.data.frame,browser_ms:performance.now()});
            });}""")
            await page.goto(base)
            await page.locator("#live-open").click()
            await page.wait_for_function("() => document.querySelector('#live-viewer').dataset.displayedFrame > 5",
                                         timeout=45000)
            await asyncio.sleep(10)
            await page.locator("#live-acquire").click()
            await page.wait_for_function("() => document.querySelector('#live-control-zone').dataset.controlled === 'true'")
            session = (await asyncio.to_thread(state))["session"]["id"]
            before_count = len(displays)
            for item in input_sequence():
                start = time.perf_counter_ns()
                await page.keyboard.down(item["key"])
                down_done = time.perf_counter_ns()
                await asyncio.sleep(max(0, HOLD_MS / 1000 - (down_done - start) / 1e9))
                await page.keyboard.up(item["key"])
                released = time.perf_counter_ns()
                await asyncio.sleep(RELEASE_MS / 1000)
                direction = 1 if item["key"] == "w" else -1
                matches = [row for row in commands if start <= row["at_ns"] <= released
                           and direction * row["base_command"][0] > 0]
                if not matches:
                    raise RuntimeError(f"No corresponding command for input {item['index']}")
                command = matches[0]
                shown = next((row for row in displays if row["at_ns"] >= start
                              and row["frame"] >= command["frame"]), None)
                if shown is None:
                    raise RuntimeError(f"No corresponding timeline for input {item['index']}")
                samples.append(dict(**item, input_ns=start, input_dispatch_done_ns=down_done,
                                    release_ns=released, command=command, display_proxy=shown,
                                    input_to_command_ms=(command["at_ns"]-start)/1e6,
                                    input_to_display_proxy_ms=(shown["at_ns"]-start)/1e6))
            await page.keyboard.press("Escape")
            # Escape dispatches a fire-and-forget release request. Wait for its
            # actual server acknowledgement rather than racing the HTTP request.
            release_started = time.perf_counter_ns()
            deadline = time.monotonic() + 5
            while True:
                final = (await asyncio.to_thread(state))["session"]
                if (final["state"]["base_command"] == [0, 0, 0]
                        and final["state"]["controller"] is None):
                    break
                if time.monotonic() >= deadline:
                    raise AssertionError(f"Escape release not acknowledged: {final}")
                await asyncio.sleep(.02)
            assert final["state"]["base_command"] == [0, 0, 0], final
            assert final["state"]["controller"] is None, final
            assert final["state"]["phase"] == "ready", final
            assert final["record_id"] is None and final["captures"] == [], final
            return dict(session_id=session, samples=samples,
                        command_latency=summary([row["input_to_command_ms"] for row in samples]),
                        display_proxy_latency=summary([row["input_to_display_proxy_ms"] for row in samples]),
                        timeline=displays[before_count:], commands=commands,
                        browser_errors=errors, final_state=final["state"], no_recording=True,
                        release_ack_ms=(time.perf_counter_ns()-release_started)/1e6,
                        edge_version=browser.version)
    finally:
        running = False
        observer.join(timeout=1)
        if browser:
            await browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path,
                        default=Path(__file__).resolve().parents[1] / "evidence/lekiwi/desktop-v28-input.json")
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--sequence", action="store_true")
    args = parser.parse_args()
    if args.sequence:
        print(json.dumps(input_sequence(), indent=2))
        return
    project = Path(__file__).resolve().parents[1]
    report = dict(method="Windows perf_counter_ns at Playwright key dispatch, corresponding WSL applied_input arrival, and matching viewer frame notification arrival",
                  display_limitation="Viewer timeline proxy only; no GPU presentation or monitor measurement. Command arrival includes WSL-to-Windows status transport. Display time includes binding transport.",
                  viewport=[1320, 910], headless=not args.headed, warmup_s=10,
                  sequence=input_sequence(), clock="Windows time.perf_counter_ns",
                  started=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    linux_root = None
    server = None
    desk = None
    thread = None
    scratch = project / "work" / ("srtp-v28-input-" + uuid.uuid4().hex[:12])
    scratch.mkdir()
    try:
        with nullcontext(str(scratch)) as temporary:
            snapshot = Path(temporary)
            report["source_commit"] = subprocess.check_output(
                ["git", "rev-parse", BASELINE], cwd=project, text=True).strip()
            archive = snapshot / "baseline.zip"
            subprocess.run(["git", "archive", "--format=zip", "--output", str(archive),
                            report["source_commit"], "scripts", "extension"], cwd=project, check=True)
            with zipfile.ZipFile(archive) as baseline:
                baseline.extractall(snapshot)
            archive.unlink()
            report["source_hashes"] = {str(path.relative_to(snapshot)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in [snapshot/"scripts/experiment-desk.py", snapshot/"scripts/experiment-desk-live.js",
                             snapshot/"extension/srtp_lekiwi/live_session.py"]}
            launcher = snapshot / "scripts/run-lekiwi.sh"
            launcher.write_text(launcher.read_text(encoding="utf-8").replace(
                'cp -a "$project/extension/." "$runtime/"',
                'cp -a "$project/extension/." "$runtime/"\nexport PYTHONPATH="$runtime:$PYTHONPATH"'), encoding="utf-8", newline="\n")
            sys.path.insert(0, str(snapshot / "scripts"))
            import experiment_desk_live
            experiment_desk_live.ASSETS = project / "work/experiment-desk-runtime/rerun-0.39.0"
            spec = importlib.util.spec_from_file_location("v28_benchmark_desk", snapshot/"scripts/experiment-desk.py")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            assert module.DESK_VERSION == 28, "Requires the V28 baseline"
            linux_root = subprocess.check_output(["wsl.exe", "-d", module.DISTRO, "--exec", "mktemp", "-d", "/tmp/srtp-v28-input.XXXXXXXX"], text=True).strip()
            subprocess.run(["wsl.exe", "-d", module.DISTRO, "--exec", "mkdir", linux_root+"/runs"], check=True)
            os.environ["SRTP_LEKIWI_ROOT"] = linux_root
            os.environ["SRTP_LIVE_TRACE"] = "1"
            os.environ["WSLENV"] = ":".join(filter(None, [os.environ.get("WSLENV", ""), "SRTP_LEKIWI_ROOT/u"]))
            server = module.LocalServer((module.HOST, 0), module.RequestHandler)
            port = server.server_address[1]
            server.authority = f"127.0.0.1:{port}"
            server.url = f"http://{server.authority}"
            server.preview_authority = f"localhost:{port}"
            server.desk = desk = module.Desk()
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                report.update(asyncio.run(measure(desk, server.url, args.headed)))
                report["status"] = "passed"
            finally:
                if desk.live:
                    process = desk.live.process
                    desk.close_live()
                    report["wsl_process_returncode"] = process.poll()
                server.shutdown()
                thread.join(timeout=3)
                server.server_close()
                report["server_thread_exited"] = not thread.is_alive()
    except Exception as error:
        report["status"] = "failed"
        report["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        if linux_root:
            assert linux_root.startswith("/tmp/srtp-v28-input.") and "/" not in linux_root[5:]
            cleaned = subprocess.run(["wsl.exe", "-d", "Ubuntu-24.04", "--exec", "rm", "-r", "--", linux_root])
            report["isolated_runtime_removed"] = cleaned.returncode == 0
        shutil.rmtree(scratch)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({key: report.get(key) for key in ["status", "command_latency", "display_proxy_latency", "error"]}))


if __name__ == "__main__":
    main()
