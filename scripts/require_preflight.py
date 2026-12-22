import json
from pathlib import Path
import sys
from evidence import identity

root = Path(sys.argv[1])
result = json.loads((root/"result.json").read_text())
if ((root/"status").read_text() != "0\n" or result["status"] != "PASS"
        or result["run"] != sys.argv[2] or result["inputs"] != identity()
        or set(result["gates"]) != {f"V{i:02}" for i in range(1,9)}
        or any(status != "PASS" for status in result["gates"].values())):
    raise SystemExit("Required browser evidence is incomplete, failed or stale")
