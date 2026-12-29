"""SimFabric in a notebook (Jupyter, Colab, VS Code):

    from simfabric_notebook import test
    test("a shelf bracket that holds 5 kg", bracket)

`bracket`: a file (STL, STEP, or a slicer's 3MF), or a part made here with build123d, CadQuery or trimesh; several of them, or a
dictionary that names them. The first time, it shows where to sign in. The project is kept in `.simfabric.json` beside the notebook,
so running the cell again tests the same design; `again=True` starts another."""
from __future__ import annotations

import html
import json
import os
import tempfile
from pathlib import Path

import simfabric

FOLDER = "from_notebook"


class Found:
    """What the test found: shown as a table, and in `checks` for a program to read."""

    def __init__(self, project):
        self.project, self.url, self.checks = project, project["url"], project["checks"]
        ran = [c for c in self.checks if c["status"] not in ("open", "skip")]
        self.held = bool(ran) and all(c["status"] in ("pass", "warn") for c in ran)

    def __repr__(self):
        return "\n".join([simfabric.found(self.project), *(f"  {simfabric.mark(c)}: {c['claim'] or c['id']}" for c in self.checks), self.url])

    def _repr_html_(self):
        e = html.escape
        rows = "".join(f"<tr><td><b>{e(simfabric.mark(c))}</b></td><td style='text-align:left'>{e(c['claim'] or c['id'])}</td><td style='text-align:left'>{e(c['why'] or '')}</td></tr>"
                       for c in self.checks)
        return f"<p>{e(simfabric.found(self.project))} <a href='{e(self.url)}' target='_blank' rel='noopener'>See it on SimFabric</a></p><table>{rows}</table>"


def _written(name, what, keep):
    """(name, file) for one thing given: a file as it is, a part as an STL in its own units, which are taken as millimetres."""
    if isinstance(what, (str, os.PathLike)):
        f = Path(what)
        if not f.is_file():
            raise simfabric.Trouble(f"there is no file {f}")
        if simfabric.private(f):
            raise simfabric.Trouble(f"{f} looks like a key, so it is not sent")
        if f.suffix.lower() != ".3mf":
            return [(name or f.stem, f.suffix.lower(), f)]
        out = []
        for i, (n, data) in enumerate(simfabric.from_3mf(f)):
            at = keep / f"{len(list(keep.iterdir()))}-{i}.stl"
            at.write_bytes(data)
            out.append((n[:-4], ".stl", at))
        return out
    at, made_by = keep / f"{len(list(keep.iterdir()))}.stl", type(what).__module__.split(".")[0]
    if made_by == "cadquery":
        import cadquery
        cadquery.exporters.export(what.toCompound() if isinstance(what, cadquery.Assembly) else what, str(at), "STL")
    elif made_by == "build123d":
        import build123d
        build123d.export_stl(what, str(at))
    elif made_by == "trimesh":
        at.write_bytes(what.export(file_type="stl"))
    else:
        raise simfabric.Trouble(f"SimFabric cannot take that as a part ({type(what).__name__}): save it as an STL or STEP file and give the file")
    return [(name or getattr(what, "label", "") or "part", ".stl", at)]


def test(brief, *parts, again=False):
    given = [(n, w) for p in parts for n, w in (p.items() if isinstance(p, dict) else [(None, p)])]
    if not given:
        raise simfabric.Trouble("give it a part or a file to test")
    known = None if again or not simfabric.HERE.is_file() else json.loads(simfabric.HERE.read_text()).get("project")
    if not simfabric.signed_in():
        simfabric.sign_in(lambda where, code: print(f"Open this page, check that it shows the code {code}, and sign in:\n\n  {where}\n", flush=True))
    with tempfile.TemporaryDirectory(prefix="simfabric-") as keep:
        files = [x for n, w in given for x in _written(n, w, Path(keep))]
        names = simfabric.named((n for n, _, _ in files), "")
        return Found(simfabric.have_tested(brief, FOLDER, [(n + end, f) for n, (_, end, f) in zip(names, files)], known=known,
                                           began=lambda p: simfabric.HERE.write_text(json.dumps({"project": p["id"]}) + "\n"),
                                           tell=lambda said: print(said, flush=True)))
