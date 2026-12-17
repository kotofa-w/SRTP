import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
import traceback

from lerobot.robots.lekiwi import LeKiwiClient, LeKiwiClientConfig

output = Path(__file__).resolve().parent / 'local-evidence'
output.mkdir(exist_ok=True)
result = {'passed': False, 'protocol': 'official LeKiwiClient; adapted state-only host'}
host = client = None
try:
    for port in (15555, 15556):
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', port))
    with (output / 'bridge-host.log').open('w') as log:
        host = subprocess.Popen([sys.executable, '-m', 'srtp_lekiwi.bridge', '--seconds', '15',
            '--output', str(output / 'bridge-run')], stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        time.sleep(1)
        client = LeKiwiClient(LeKiwiClientConfig(remote_ip='127.0.0.1', cameras={},
            port_zmq_cmd=15555, port_zmq_observations=15556, connect_timeout_s=4))
        client.connect()
        before = client.get_observation()
        action = {name: 0. for name in client.action_features}
        action.update({'x.vel': .03, 'arm_shoulder_pan.pos': 10.})
        samples = []
        for _ in range(60):
            client.send_action(action)
            time.sleep(.1)
            obs = client.get_observation()
            samples.append({key: float(obs[key]) for key in client.action_features})
        # Stop sending to test that the host watchdog really zeroes wheel commands.
        time.sleep(1.8)
        after = client.get_observation()
        shoulder = samples[-1]['arm_shoulder_pan.pos'] - before['arm_shoulder_pan.pos']
        peak = max(abs(row['x.vel']) for row in samples)
        plausible = all(abs(row['x.vel']) < .2 and abs(row['arm_shoulder_pan.pos']) < 30 for row in samples)
        result.update(shoulder_delta_deg=shoulder, peak_xvel=peak, watchdog_xvel=float(after['x.vel']),
            watchdog_shoulder_deg=float(after['arm_shoulder_pan.pos']), plausible=plausible, samples=samples)
        result['passed'] = plausible and 2 < shoulder < 20 and .005 < peak < .2 and abs(after['x.vel']) < .005
except Exception as error:
    result.update(error=repr(error), traceback=traceback.format_exc())
finally:
    if client is not None and client.is_connected:
        client.disconnect()
    if host is not None:
        if host.poll() is None:
            os.killpg(host.pid, signal.SIGINT)
            try:
                host.wait(timeout=4)
            except subprocess.TimeoutExpired:
                os.killpg(host.pid, signal.SIGKILL)
                host.wait(timeout=2)
        result.update(host_returncode=host.returncode, host_reaped=True)
    result['ports_released'] = True
    for port in (15555, 15556):
        try:
            with socket.socket() as probe:
                probe.bind(('127.0.0.1', port))
        except OSError:
            result['ports_released'] = False
    (output / 'bridge-smoke.json').write_text(json.dumps(result, indent=2))
    print(json.dumps({k:v for k,v in result.items() if k!='samples'}, indent=2))
sys.exit(0 if result['passed'] else 1)
