"""SimFabric for a KiCad board: what the button does, whichever way KiCad runs the plugin (`__init__.py` up to KiCad 10,
`ipc.py` from KiCad 11 on).

The board, its schematics and its rules go to a SimFabric project, KiCad's own rule checks are registered there as its tests,
and the project's page opens in the browser, where the results appear. The project is remembered beside the board, in
`<board>.simfabric.json`. Nothing in the KiCad project is changed."""
import html
import json
import tempfile
import threading
import webbrowser
from pathlib import Path

try:
    from . import simfabric
except ImportError:                      # KiCad 11 runs a file, not a package
    import simfabric

simfabric.CLIENT, simfabric.AGENT = "fabric-addon", "simfabric-kicad"
FOLDER = "from_kicad"
KEPT = {".kicad_sch", ".kicad_pro", ".kicad_dru", ".kicad_sym", ".kicad_mod", ".kicad_wks"}
NAMED = {"fp-lib-table", "sym-lib-table"}
_busy = threading.Lock()


def page(title, said, link=None, words="Go on"):
    """A small page on this computer, for what KiCad has no place to say."""
    at = Path(tempfile.gettempdir()) / "simfabric-kicad.html"
    at.write_text(f"""<!doctype html><meta charset="utf-8"><title>SimFabric</title><body style="font:18px/1.5 system-ui;max-width:34em;margin:15vh auto;padding:0 24px">
<h1 style="font-size:26px">{html.escape(title)}</h1><p style="white-space:pre-line">{html.escape(said)}</p>""" + (f'<p><a href="{html.escape(link)}">{html.escape(words)}</a></p>' if link else ""), "utf-8")
    webbrowser.open(at.as_uri())


def files_of(folder, saved, name):
    """The board as it is on screen (`saved`, a copy), and what belongs to it in its folder."""
    out = [(f"{name}.kicad_pcb", saved)]
    for p in sorted(Path(folder).rglob("*")):
        rel = p.relative_to(folder)
        if p.is_file() and not p.is_symlink() and (p.suffix in KEPT or p.name in NAMED) and not any(x.startswith((".", "_autosave")) or x.endswith("-backups") for x in rel.parts):
            out.append((rel.as_posix(), p))
    return out


def checks_of(files, name):
    """KiCad's own checks, run again in SimFabric's copy of KiCad."""
    at = f"{FOLDER}/{name}"
    run = f"python3 {FOLDER}/simfabric_check.py"
    q = "'" + at.replace("'", "'\\''")
    out = [{"id": "kicad-drc", "claim": "The board keeps its own design rules, with every connection routed (KiCad's design rule check)",
            "command": f"{run} drc {q}.kicad_pcb'", "kind": "inspected", "timeout_s": 600, "depends_on": [f"{at}.kicad_pcb"]}]
    if any(n == f"{name}.kicad_sch" for n, _ in files):
        out.append({"id": "kicad-erc", "claim": "The schematic has no electrical rule errors (KiCad's electrical rules check)",
                    "command": f"{run} erc {q}.kicad_sch'", "kind": "inspected", "timeout_s": 600, "depends_on": [f"{at}.kicad_sch"]})
    return out


def test(folder, name, saved, tell=print):
    """`folder`: the KiCad project's. `name`: the board's, without its ending. `saved`: a copy of it as it is now."""
    kept = Path(folder) / f"{name}.simfabric.json"
    try:
        known = json.loads(kept.read_text()).get("project")
    except (OSError, ValueError, AttributeError):
        known = None
    files = files_of(folder, saved, name) + [("simfabric_check.py", Path(__file__).with_name("simfabric_check.py"))]

    def began(p):
        kept.write_text(json.dumps({"project": p["id"]}) + "\n")
        webbrowser.open(p["url"])
    return simfabric.have_tested(f"The circuit board {name}", FOLDER, files, checks=checks_of(files, name), known=known, began=began, tell=tell)


def run(folder, name, saved, tell=print):
    """The whole button: signed in first when need be. Says what went wrong on a page, and returns what was found."""
    if not _busy.acquire(blocking=False):
        page("Still working", "SimFabric is testing a board already. Its page shows how far it is.")
        return None
    try:
        if not simfabric.signed_in():
            simfabric.sign_in(lambda where, code: page("Sign in to SimFabric", f"Your code is {code}\n\nThe next page must show the same code. Then come back to KiCad: "
                                                       "the test starts by itself.", where, "Sign in"))
        return test(folder, name, saved, tell)
    except simfabric.Trouble as ex:
        page("That did not work", str(ex), simfabric.SITE, "Open SimFabric")
    except OSError as ex:
        page("That did not work", f"SimFabric could not be reached: {getattr(ex, 'reason', ex)}")
    finally:
        _busy.release()
    return None
