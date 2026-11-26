"""Run the project CLI with bounded waiting and explicit completion checks."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parent.parent


def classify(stdout, stderr, exit_code, watchdog_timeout=False, expected=None):
    events = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append(event)
    result = next((e.get('result') for e in reversed(events)
                   if e.get('event') == 'result'), None)
    result = result if isinstance(result, dict) else {}
    response = result.get('response', '')
    response = response if isinstance(response, str) else ''
    reason = result.get('finished_reason')
    cli_timeout = reason == 'print_timeout' or 'print timeout after' in stderr
    failures = []
    if watchdog_timeout:
        failures.append('watchdog_timeout')
    if cli_timeout:
        failures.append('cli_print_timeout')
    if exit_code != 0:
        failures.append('nonzero_exit')
    if reason:
        failures.append('finished_reason:' + str(reason))
    if 'AGY_ERROR' in stderr or 'AGY_ERROR' in stdout:
        failures.append('agy_error')
    if result.get('status') != 'SUCCESS':
        failures.append('missing_success_result')
    if result.get('denied_actions'):
        failures.append('denied_actions')
    if not response.strip():
        failures.append('empty_response')
    if expected is not None and response.strip() != expected:
        failures.append('unexpected_reply')
    tools = [e['step_update'].get('tool_name') for e in events
             if e.get('step_update', {}).get('step_type') == 'tool']
    return {'response_completed': not failures, 'failures': failures,
            'exit_code': exit_code, 'finished_reason': reason,
            'cli_print_timeout': cli_timeout, 'watchdog_timeout': watchdog_timeout,
            'tool_events': tools, 'result': result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prompt-file', type=Path, required=True)
    parser.add_argument('--model', default='gemini-3.8-flash-high')
    parser.add_argument('--conversation')
    parser.add_argument('--settings', type=Path)
    parser.add_argument('--mode', choices=['plan', 'accept-edits', 'auto'])
    parser.add_argument('--timeout-seconds', type=int, default=480)
    parser.add_argument('--expect')
    args = parser.parse_args()
    if args.timeout_seconds < 1:
        parser.error('--timeout-seconds must be positive')
    config = json.loads((ROOT / 'scripts/antigravity-runtime.json').read_text(encoding='utf-8'))
    executable = ROOT / config['executable']
    if not executable.is_file():
        parser.error('Configured CLI is missing; install the verified official runtime first.')
    with executable.open('rb') as source:
        digest = hashlib.file_digest(source, 'sha512').hexdigest()
    if digest != config['sha512']:
        parser.error('CLI checksum differs from the verified manifest; review the runtime update first.')
    prompt = args.prompt_file.read_text(encoding='utf-8-sig')
    env = dict(os.environ)
    inherited_path = env.get('Path', env.get('PATH', ''))
    for key in list(env):
        if key.lower() in ('path', 'http_proxy', 'https_proxy', 'all_proxy', 'no_proxy'):
            del env[key]
    env.update(PATH=inherited_path, HTTP_PROXY=config['proxy_url'],
               HTTPS_PROXY=config['proxy_url'], ALL_PROXY=config['proxy_url'],
               NO_PROXY=config['no_proxy'], AGY_CLI_DISABLE_AUTO_UPDATE='true')
    command = [str(executable), '--model', args.model,
               '--print-timeout', f'{args.timeout_seconds}s',
               '--output-format', 'stream-json']
    for flag, value in [('--conversation', args.conversation), ('--settings', args.settings),
                        ('--mode', args.mode)]:
        if value is not None:
            command.extend([flag, str(value)])
    command.extend(['--print', prompt])
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8]
    output = ROOT / 'work/antigravity-runs' / run_id
    output.mkdir(parents=True)
    command[1:1] = ['--log-file', str(output / 'cli.log')]
    start = time.monotonic()
    with (output / 'stdout.jsonl').open('wb') as stdout, (output / 'stderr.log').open('wb') as stderr:
        options = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}
        process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=stdout, stderr=stderr, **options)
        metadata = {'pid': process.pid, 'model': args.model, 'cli_version': config['version'],
                    'timeout_seconds': args.timeout_seconds, 'conversation': args.conversation}
        (output / 'process.json').write_text(json.dumps(metadata, indent=2), encoding='utf-8')
        print(json.dumps({'logs': str(output), 'pid': process.pid}), flush=True)
        timed_out = False
        try:
            exit_code = process.wait(timeout=args.timeout_seconds + 30)
        except subprocess.TimeoutExpired:
            timed_out = True
            process.terminate()
            exit_code = process.wait(timeout=15)
    summary = classify((output / 'stdout.jsonl').read_text(encoding='utf-8-sig', errors='replace'),
                       (output / 'stderr.log').read_text(encoding='utf-8', errors='replace'),
                       exit_code, timed_out, args.expect)
    summary.update(metadata, elapsed_seconds=round(time.monotonic() - start, 2), logs=str(output))
    (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=True), flush=True)
    return 0 if summary['response_completed'] else 2


if __name__ == '__main__':
    sys.exit(main())
