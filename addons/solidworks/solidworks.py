"""SimFabric for SOLIDWORKS: sends the open part or assembly, has SimFabric test it, and says what it found. Started by
"Test in SimFabric.cmd" beside it. SOLIDWORKS' side is `export.ps1`; here is the rest."""
import json
import subprocess
import sys
import tempfile
import textwrap
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import simfabric  # noqa: E402

simfabric.CLIENT, simfabric.AGENT = "fabric-addon", "simfabric-solidworks"
FOLDER, MOST = "from_solidworks", 200


def exported(to):
    """Where the open design is kept, its copies written into `to`."""
    r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(Path(__file__).with_name("export.ps1")), "-To", str(to)],
                       capture_output=True, encoding="utf-8", errors="replace")
    if r.returncode or not r.stdout.strip():
        raise simfabric.Trouble(r.stderr.strip() or "SOLIDWORKS did not answer. Close any window it has open, and try again.")
    return Path(r.stdout.strip().splitlines()[-1])


def say(text, before=""):
    print(textwrap.fill(text, 100, initial_indent=before, subsequent_indent=" " * len(before)), flush=True)


def show(where, code):
    say(f"Your browser is opening SimFabric. Check that the page shows {code}, and sign in there.")
    webbrowser.open(where)


def main():
    print("\n  SimFabric\n")
    try:
        with tempfile.TemporaryDirectory(prefix="simfabric-") as keep:
            design = exported(keep)
            files = sorted(p for p in Path(keep).iterdir() if p.is_file())
            solid = [p for p in files if p.suffix.lower() == ".stl"]
            if not solid or len(solid) > MOST:
                raise simfabric.Trouble("SOLIDWORKS exported no solid parts." if not solid else f"It has {len(solid)} parts, and {MOST} can be sent.")
            say(f"{design.name}: {len(solid)} part{'' if len(solid) == 1 else 's'} to send.")
            beside = design.with_name(design.stem + ".simfabric.json")
            kept = json.loads(beside.read_text(encoding="utf-8")) if beside.is_file() else {}
            if not simfabric.signed_in():
                simfabric.sign_in(show)
            brief = input("What is it, and what must it do?\n" + (f"(Enter keeps: {kept['brief']})\n" if kept.get("brief") else "") + "> ").strip() or kept.get("brief", "")
            if len(brief) < 3:
                raise simfabric.Trouble("Say what it is first.")
            names = simfabric.named((p.stem for p in files), "")
            p = simfabric.have_tested(brief, FOLDER, [(n + f.suffix.lower(), f) for n, f in zip(names, files)], known=kept.get("project"), tell=say,
                                      began=lambda p: beside.write_text(json.dumps({"project": p["id"], "brief": brief}, ensure_ascii=False), encoding="utf-8"))
        print()
        say(simfabric.found(p))
        for c in p["checks"]:
            say(c["claim"] or c["id"], f"  {simfabric.mark(c)}: ")
        say(p["url"])
        webbrowser.open(p["url"])
        return 0
    except simfabric.Trouble as ex:
        say(str(ex))
    except OSError as ex:
        say(f"That did not work: {getattr(ex, 'reason', ex)}")
    except (KeyboardInterrupt, EOFError):
        pass
    return 1


if __name__ == "__main__":
    sys.exit(main())
