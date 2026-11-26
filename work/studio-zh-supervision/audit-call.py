"""Bounded, read-only Antigravity call audit with immediate file logging."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'call-audit'
OUT.mkdir(exist_ok=True)
NETWORK = Path('D:/Agent/Chatgpt/Agent协作/work/antigravity-validation/network.json')
EXE = Path('D:/Agent/Chatgpt/Agent协作/work/antigravity-validation/bin/agy.exe')
network = json.loads(NETWORK.read_text(encoding='utf-8'))
env = dict(os.environ)
inherited_path = env.get('Path', env.get('PATH', ''))
for key in list(env):
    if key.lower() in ('path', 'http_proxy', 'https_proxy', 'all_proxy', 'no_proxy'):
        del env[key]
env.update(PATH=inherited_path, HTTP_PROXY=network['proxyUrl'],
           HTTPS_PROXY=network['proxyUrl'], ALL_PROXY=network['proxyUrl'],
           NO_PROXY=network['noProxy'], AGY_CLI_DISABLE_AUTO_UPDATE='true')
clean = '--clean' in sys.argv
prefix = 'fresh-high-clean' if clean else 'fresh-high'
limit = 210 if clean else 120
args = [str(EXE), '--model', 'gemini-3.8-flash-high', '--effort', 'high',
        '--mode', 'plan', '--print-timeout', '3m' if clean else '90s',
        '--output-format', 'stream-json', '--print',
        'This is a read-only invocation health check. Do not use any tools, '
        'read files, edit files, run commands, or continue any prior task. '
        'Reply with exactly: SRTP_CALL_OK']
start = time.monotonic()
with (OUT / f'{prefix}.jsonl').open('wb') as stdout, (OUT / f'{prefix}.stderr.log').open('wb') as stderr:
    proc = subprocess.Popen(args, cwd=ROOT.parents[1], env=env, stdout=stdout,
                            stderr=stderr, creationflags=subprocess.CREATE_NO_WINDOW)
    (OUT / f'{prefix}-process.json').write_text(json.dumps({'pid': proc.pid, 'model': 'gemini-3.8-flash-high',
        'mode': 'plan', 'fresh_session': True, 'timeout_seconds': limit}), encoding='utf-8')
    timed_out = False
    try:
        code = proc.wait(timeout=limit)
    except subprocess.TimeoutExpired:
        timed_out = True
        proc.terminate()
        code = proc.wait(timeout=15)
events = []
for line in (OUT / f'{prefix}.jsonl').read_text(encoding='utf-8-sig', errors='replace').splitlines():
    try:
        events.append(json.loads(line))
    except json.JSONDecodeError:
        pass
result = next((e.get('result') for e in reversed(events) if e.get('event') == 'result'), None)
tools = [e['step_update'].get('tool_name') for e in events
         if e.get('step_update', {}).get('step_type') == 'tool']
summary = {'exit_code': code, 'timed_out': timed_out,
           'elapsed_seconds': round(time.monotonic() - start, 2),
           'tool_events': tools, 'result': result}
stderr = (OUT / f'{prefix}.stderr.log').read_text(encoding='utf-8', errors='replace')
summary['cli_print_timeout'] = 'print timeout after' in stderr
summary['verified_reply'] = bool(result and result.get('response', '').strip() == 'SRTP_CALL_OK'
                                 and not timed_out and not summary['cli_print_timeout'] and not tools)
(OUT / f'{prefix}-summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(summary, ensure_ascii=True))
