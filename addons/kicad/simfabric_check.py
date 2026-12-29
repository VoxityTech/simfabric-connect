"""KiCad's own checks of this board, as SimFabric runs them: python3 simfabric_check.py drc board.kicad_pcb (or erc x.kicad_sch).
The last line is the verdict, as JSON."""
import json
import os
import subprocess
import sys
import tempfile


def main(what, path):
    report = os.path.join(tempfile.mkdtemp(), "report.json")
    kind = ["pcb", "drc"] if what == "drc" else ["sch", "erc"]
    r = subprocess.run(["kicad-cli", *kind, "--format", "json", "--severity-error", "-o", report, path], capture_output=True, text=True)
    if not os.path.exists(report):
        sys.exit(f"KiCad could not read {path}: {(r.stderr or r.stdout).strip()[-600:]}")
    got = json.load(open(report))
    if what == "drc":
        errors, open_ = got.get("violations") or [], got.get("unconnected_items") or []
    else:
        errors, open_ = [v for s in got.get("sheets") or [] for v in s.get("violations") or []], []
    said = {"pass": not errors and not open_, "measured": {"errors": len(errors)}, "target": {"errors": 0},
            "details": [f"{v.get('description')}: " + "; ".join(i.get("description", "") for i in v.get("items") or []) for v in [*errors, *open_]][:30]}
    if what == "drc":
        said["measured"]["not_connected"], said["target"]["not_connected"] = len(open_), 0
    print(json.dumps(said))


main(*sys.argv[1:3])
