"""Run the T1–T6 scripted continuous-push baseline in the project Python environment."""
import argparse
import json
from pathlib import Path

from srtp_lekiwi.push_tasks import TASKS, recheck_case, run_suite
from srtp_lekiwi.tools import tool_names


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for metrics and raw physics traces")
    parser.add_argument("--tool", choices=tool_names(), default="compliant")
    parser.add_argument("--task", choices=TASKS, action="append")
    parser.add_argument("--seed", type=int, action="append")
    parser.add_argument("--plate-diagnostics", action="store_true",
                        help="save passive per-step plate contact loads, slip, moments and friction")
    parser.add_argument("--recheck", action="store_true", help="verify an existing case instead of running physics")
    options = parser.parse_args()
    if options.recheck:
        if options.task or options.seed or options.plate_diagnostics:
            parser.error("--recheck accepts an existing episode only, without run options")
        print(json.dumps(recheck_case(options.output), indent=2))
        return
    if options.plate_diagnostics and options.tool == "claw":
        parser.error("--plate-diagnostics requires a plate")
    result = run_suite(options.output, tasks=options.task, seeds=options.seed or (0, 1, 2),
                       tool=options.tool, plate_diagnostics=options.plate_diagnostics)
    print(json.dumps({key: value for key, value in result.items() if key != "cases"}, indent=2))
    if result["execution_errors"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
