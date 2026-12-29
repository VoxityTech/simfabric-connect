#!/usr/bin/env python3
"""Packs the add-ons for the programs that load them: python3 connect/addons/build.py [folder]. Into `dist/` beside this file.
Run by hand it also downloads Python for the SOLIDWORKS one (13 MB, from python.org, its sum checked): few Windows PCs have it.

  simfabric-blender-<v>.zip       Blender: Preferences, Get Extensions, Install from Disk
  simfabric-kicad-<v>.zip         KiCad 8 to 10: Plugin and Content Manager, Install from File
  simfabric-kicad11-<v>.zip       KiCad 11 and later, the same way
  simfabric-fusion-<v>.zip        Fusion: unpack into the AddIns folder
  simfabric-freecad-<v>.zip       FreeCAD 1.1 and later: unpack into its Mod folder
  simfabric_orca-<v>-...whl       OrcaSlicer 2.5 and later: Plugins, Install local plugin
  simfabric-rhino-<v>.zip         Rhino 8: unpack, and make a button for it
  simfabric-solidworks-<v>.zip    SOLIDWORKS on Windows: unpack, and double-click

Each carries its own copy of the command line (`../cli/simfabric.py`): there is one client, and nothing to install beside it."""
import base64
import hashlib
import io
import json
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLIENT = HERE.parent / "cli" / "simfabric.py"
VERSION = re.search(r'^version = "(.+)"', (HERE / "blender" / "blender_manifest.toml").read_text(), re.M).group(1)
WHO = {"name": "Voxity Technologies", "contact": {"web": "https://simfabric.tech"}}


def pack(to, files):
    with zipfile.ZipFile(to, "w", zipfile.ZIP_DEFLATED) as z:
        for name, what in sorted(files.items()):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))              # the same files make the same package
            info.external_attr, info.compress_type = 0o644 << 16, zipfile.ZIP_DEFLATED
            z.writestr(info, what if isinstance(what, (bytes, str)) else what.read_bytes())
    return to


def kicad_metadata(runtime, least, most=None):
    version = {"version": VERSION, "status": "testing", "kicad_version": least, "runtime": runtime, **({"kicad_version_max": most} if most else {})}
    return json.dumps({
        "$schema": "https://go.kicad.org/pcm/schemas/v1", "name": "SimFabric", "description": "Test a board in SimFabric before you order it",
        "description_full": "One button sends the open board to your SimFabric account, runs KiCad's own checks on it there, tries to break them, and shows "
                            "what was found. Needs a SimFabric account.",
        "identifier": "tech.simfabric.kicad", "type": "plugin", "author": WHO, "maintainer": WHO,
        "license": "Apache-2.0", "resources": {"homepage": "https://simfabric.tech"}, "versions": [version]}, indent=2)


def wheel(to, name, files, metadata):
    """A Python wheel: the files, and beside them what they are and the sum of each."""
    info = f"{name}-{VERSION}.dist-info"
    files = {n: w if isinstance(w, bytes) else w.read_bytes() for n, w in files.items()} | {
        f"{info}/METADATA": metadata, f"{info}/top_level.txt": name.encode() + b"\n",
        f"{info}/WHEEL": b"Wheel-Version: 1.0\nGenerator: simfabric\nRoot-Is-Purelib: true\nTag: py3-none-any\n"}
    sums = [f"{n},sha256={base64.urlsafe_b64encode(hashlib.sha256(d).digest()).decode().rstrip('=')},{len(d)}" for n, d in sorted(files.items())]
    return pack(to / f"{name}-{VERSION}-py3-none-any.whl", files | {f"{info}/RECORD": "\n".join([*sums, f"{info}/RECORD,,"]) + "\n"})


PYTHON = "https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip"
PYTHON_SUM = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"


def windows_python():
    with urllib.request.urlopen(PYTHON, timeout=120) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != PYTHON_SUM:
        raise SystemExit(f"{PYTHON} is not the file it was")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {f"SimFabric/python/{n}": z.read(n) for n in z.namelist() if not n.endswith("/")}


def build(to, python=None):
    """`python`: the files of Python for Windows, for a computer that has none."""
    to.mkdir(parents=True, exist_ok=True)
    b, k, f = HERE / "blender", HERE / "kicad", HERE / "fusion" / "SimFabric"
    fc, orca, rh, sw = HERE / "freecad", HERE / "orca", HERE / "rhino", HERE / "solidworks"
    inside = "SimFabric/freecad/SimFabric"
    shared = {"plugins/simfabric.py": CLIENT, **{f"plugins/{n}": k / n for n in ("board.py", "simfabric_check.py", "icon.png")}, "resources/icon.png": k / "icon64.png"}
    return [
        pack(to / f"simfabric-blender-{VERSION}.zip", {"__init__.py": b / "__init__.py", "blender_manifest.toml": b / "blender_manifest.toml", "LICENSE": b / "LICENSE", "simfabric.py": CLIENT}),
        pack(to / f"simfabric-kicad-{VERSION}.zip", {**shared, "plugins/__init__.py": k / "__init__.py", "metadata.json": kicad_metadata("swig", "8.0", "10.99")}),
        pack(to / f"simfabric-kicad11-{VERSION}.zip", {**shared, **{f"plugins/{n}": k / n for n in ("ipc.py", "plugin.json", "requirements.txt")},
                                                       "metadata.json": kicad_metadata("ipc", "11.0")}),
        pack(to / f"simfabric-fusion-{VERSION}.zip", {f"SimFabric/{n}": f / n for n in ("SimFabric.py", "SimFabric.manifest")} | {"SimFabric/workshop_client.py": CLIENT}),
        pack(to / f"simfabric-freecad-{VERSION}.zip", {"SimFabric/package.xml": fc / "package.xml", f"{inside}/simfabric.py": CLIENT,
                                                        f"{inside}/resources/SimFabric.png": k / "icon64.png",
                                                        **{f"{inside}/{p.name}": p for p in (fc / "freecad" / "SimFabric").glob("*.py")}}),
        wheel(to, "simfabric_orca", {"simfabric_orca/__init__.py": orca / "simfabric_orca" / "__init__.py", "simfabric_orca/simfabric.py": CLIENT}, (orca / "METADATA").read_bytes()),
        pack(to / f"simfabric-rhino-{VERSION}.zip", {"SimFabric/simfabric.py": CLIENT, **{f"SimFabric/{n}": rh / n for n in ("simfabric_rhino.py", "README.txt")}}),
        pack(to / f"simfabric-solidworks-{VERSION}.zip", {"SimFabric/simfabric.py": CLIENT, **(python or {}), **{
            f"SimFabric/{n}": sw / n for n in ("solidworks.py", "export.ps1", "Test in SimFabric.cmd", "README.txt")}}),
    ]


if __name__ == "__main__":
    for made in build(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "dist", windows_python()):
        print(made)
