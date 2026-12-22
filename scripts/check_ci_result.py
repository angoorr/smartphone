"""Report the actual preflight failure before attempting to build the release."""
import json
from pathlib import Path
import re
import sys


def check(directory, expected_run):
    result = json.loads((directory/"result.json").read_text())
    code = (directory/"status").read_text()
    if result.get("run") != expected_run:
        raise ValueError("Preflight result belongs to a different run")
    if code != "0\n" or result.get("status") != "PASS":
        stage = result.get("failing_stage") or "unknown stage"
        error = result.get("exception") or "unknown exception"
        frame = (result.get("frames") or [{}])[-1]
        position = f'{frame.get("file","?")}:{frame.get("line","?")}'
        raise ValueError(f"Browser preflight failed at {stage}. {error} ({position}). See the preflight artifact.")
    if not re.fullmatch("[0-9a-f]{64}", result.get("inputs", "")):
        raise ValueError("Preflight input fingerprint is missing or invalid")
    if result.get("gates") != {f"V{i:02}":"PASS" for i in range(1,9)}:
        raise ValueError("Some mandatory preflight checks did not pass")


if __name__=="__main__":
    try:
        check(Path(sys.argv[1]),sys.argv[2])
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Release blocked. {exc}") from None
