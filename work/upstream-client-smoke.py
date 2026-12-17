"""Bounded original upstream host -> official LeRobot client smoke test."""
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
import traceback

OUT = Path(__file__).resolve().parent / 'local-evidence'
OUT.mkdir(exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)
result = {'host': 'unmodified lekiwi_sim_host', 'address': '127.0.0.1', 'passed': False,
          'configured_timestep': float(os.environ.get('TIMESTEP', '.001'))}
host = None
client = None
alarm = lambda *_: (_ for _ in ()).throw(TimeoutError('45-second smoke-test deadline'))
signal.signal(signal.SIGALRM, alarm)
signal.alarm(45)
try:
    for port in (5555, 5556):
        with socket.socket() as probe:
            probe.bind(('0.0.0.0', port))
    from lerobot.robots.lekiwi import LeKiwiClient, LeKiwiClientConfig
    with (OUT / 'upstream-client-host-03.log').open('w') as log:
        host = subprocess.Popen([str(Path(sys.executable).parent / 'lekiwi_sim_host'), '--frequency', '30'],
            stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        result['host_pid'] = host.pid
        time.sleep(5)
        if host.poll() is not None:
            raise RuntimeError(f'Host exited during startup: {host.returncode}')
        client = LeKiwiClient(LeKiwiClientConfig(remote_ip='127.0.0.1', cameras={}, connect_timeout_s=5))
        client.connect()
        before = client.get_observation()
        result['observation_keys'] = list(before)
        result['before'] = {k: float(before[k]) for k in client.action_features}
        action = {key: 0. for key in client.action_features}
        action.update({'arm_shoulder_pan.pos': 10., 'x.vel': .03})
        samples = []
        for _ in range(60):
            client.send_action(action)
            time.sleep(.1)
            observation = client.get_observation()
            samples.append({k: float(observation[k]) for k in client.action_features})
            if host.poll() is not None:
                raise RuntimeError(f'Host exited during control: {host.returncode}')
        stop = {**action, 'x.vel': 0.}
        for _ in range(15):
            client.send_action(stop)
            time.sleep(.1)
        observation = client.get_observation()
        after_stop = {k: float(observation[k]) for k in client.action_features}
        result.update(samples=samples, after_stop=after_stop,
            maximum_observed_xvel=max(abs(row['x.vel']) for row in samples),
            maximum_shoulder_delta_deg=max(abs(row['arm_shoulder_pan.pos'] - result['before']['arm_shoulder_pan.pos']) for row in samples))
        result['response_plausible'] = all(abs(row['x.vel']) < 1 and abs(row['arm_shoulder_pan.pos']) <= 180 for row in samples)
        result['passed'] = result['maximum_observed_xvel'] > .001 and result['maximum_shoulder_delta_deg'] > 2 and result['response_plausible']
        if not result['passed']:
            raise RuntimeError('Client send succeeded but measured physical response did not meet smoke thresholds')
except BaseException as error:
    result['error'] = repr(error)
    result['traceback'] = traceback.format_exc()
finally:
    signal.alarm(0)
    if client is not None and client.is_connected:
        try:
            client.send_action({key: 0. for key in client.action_features})
            client.disconnect()
        except Exception as error:
            result['client_cleanup_error'] = repr(error)
    if host is not None:
        if host.poll() is None:
            os.killpg(host.pid, signal.SIGINT)
            try:
                host.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(host.pid, signal.SIGKILL)
                host.wait(timeout=3)
        result['host_returncode'] = host.returncode
        result['host_reaped'] = host.poll() is not None
    (OUT / 'upstream-client-smoke-03.json').write_text(json.dumps(result, indent=2))
    print(json.dumps({k: v for k, v in result.items() if k != 'samples'}, indent=2))
sys.exit(0 if result['passed'] else 1)
