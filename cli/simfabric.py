#!/usr/bin/env python3
"""simfabric: SimFabric's workshop from a terminal, a script or a build server. Python 3.9 or newer, nothing to install.

  simfabric login                       sign in through your browser (or set SIMFABRIC_KEY to an API key)
  simfabric new "a desk lamp that folds flat"    start a project for this folder
  simfabric check part.stl ... --brief "a shelf bracket for 5 kg"    test parts as they are: STL, STEP, or a slicer's 3MF
  simfabric push [paths...]             send this folder, or some of it
  simfabric run -- <command>            run a command in the project's workshop
  simfabric step <tool> '<json>'        use any of the workshop's tools
  simfabric test [--strict]             have SimFabric rerun and attack every check, and wait for what it finds
                                        (--summary FILE adds the result to a file, as Markdown)
  simfabric status                      where the project stands
  simfabric pull [path] [-o file]       bring back one file, or everything as a zip
  simfabric list | stop | logout

The project of a folder is kept in .simfabric.json; --project or SIMFABRIC_PROJECT names another.
`test` and `check` end with 0 when every check held, 1 when one did not (or, with --strict, was weak), and 2 when it could not be run."""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

SITE = os.environ.get("SIMFABRIC_URL", "https://simfabric.tech").rstrip("/")
HOME = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "simfabric" / "session.json"
HERE = Path(".simfabric.json")
PART = 4_000_000
CLIENT, AGENT = "fabric-cli", "simfabric-cli"        # who is asking; an add-on (`connect/addons/`) says so here
SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__", ".DS_Store", HERE.name}


class Trouble(Exception):
    """What went wrong, in words for the person. `code`: SimFabric's answer, when it gave one."""

    def __init__(self, said, code=None):
        super().__init__(said)
        self.code = code


# ---- talking to SimFabric
def _send(method, path, body=None, token=None, raw=None):
    data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
    headers = {"User-Agent": AGENT, "Accept": "*/*"}
    if data is not None:
        headers["Content-Type"] = "application/octet-stream" if raw is not None else "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return urllib.request.urlopen(urllib.request.Request(SITE + path, data=data, method=method, headers=headers), timeout=120)


def _said(ex):
    try:
        got = json.loads(ex.read())
        return got.get("error_description") or got.get("error") or got.get("detail") or ""
    except (ValueError, AttributeError):
        return ""


def _saved():
    try:
        got = json.loads(HOME.read_text())
        return got if got.get("site") == SITE else None          # a sign-in is only ever sent to the site it is for
    except (OSError, ValueError):
        return None


def _save(tokens):
    HOME.parent.mkdir(parents=True, exist_ok=True)
    new = HOME.with_suffix(".new")
    new.unlink(missing_ok=True)
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump({"site": SITE, "client": tokens.get("client") or CLIENT, "access_token": tokens["access_token"], "refresh_token": tokens["refresh_token"]}, f)
    new.replace(HOME)


def call(method, path, body=None, raw=None):
    """An answer of the API, signed in. Waits and tries again when told to, renews a sign-in once."""
    key, renewed, waits = os.environ.get("SIMFABRIC_KEY"), False, 0
    while True:
        s = None if key else _saved()
        if not key and not s:
            raise Trouble("sign in first: simfabric login (or set SIMFABRIC_KEY)", 401)
        try:
            return _send(method, "/api/v1" + path, body, key or s["access_token"], raw)
        except urllib.error.HTTPError as ex:
            if ex.code == 401 and s and not renewed:
                renewed = True
                try:
                    client = s.get("client") or "fabric-cli"            # a sign-in stays with the program it was given to
                    _save({**json.load(_send("POST", "/console/auth/device/token", {
                        "grant_type": "refresh_token", "refresh_token": s["refresh_token"], "client_id": client})), "client": client})
                    continue
                except urllib.error.HTTPError:
                    raise Trouble("your sign-in has ended: sign in again (simfabric login)", 401)
            if ex.code == 429 and ex.headers.get("Retry-After", "").isdigit() and waits < 5:
                waits += 1
                time.sleep(min(int(ex.headers["Retry-After"]), 60))
                continue
            raise Trouble(_said(ex) or f"SimFabric answered {ex.code}", ex.code)


def ask(method, path, body=None, raw=None):
    with call(method, path, body, raw) as r:
        return json.load(r)


def project(a):
    sid = a.project or os.environ.get("SIMFABRIC_PROJECT")
    if not sid and HERE.is_file():
        sid = json.loads(HERE.read_text()).get("project")
    if not sid:
        raise Trouble("no project here: start one with simfabric new, or name it with --project")
    return urllib.parse.quote(sid, safe="")


def signed_in():
    return bool(os.environ.get("SIMFABRIC_KEY") or _saved())


def sign_in(show, stopped=lambda: False):
    """`show(address, code)`: the person opens the address, checks that it shows the code and signs in. Waits until they have."""
    grant = json.load(_send("POST", "/console/auth/device/code", {"client_id": CLIENT}))
    show(urllib.parse.urljoin(SITE, grant["verification_uri_complete"]), grant["user_code"])
    end = time.time() + grant["expires_in"]
    while time.time() < end and not stopped():
        time.sleep(grant["interval"])
        try:
            got = json.load(_send("POST", "/console/auth/device/token", {
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code", "device_code": grant["device_code"], "client_id": CLIENT}))
        except urllib.error.HTTPError as ex:
            got = json.loads(ex.read() or b"{}")
        if got.get("access_token"):
            _save(got)
            return
        if got.get("error") not in ("authorization_pending", "slow_down"):
            raise Trouble(got.get("error_description") or "that did not work: try again")
    raise Trouble("nobody signed in, so the code was dropped: start again")


def send(sid, files):
    """Send files into a project: (their path there, where they are here). Small ones together, large ones in parts."""
    batch, size = [], 0

    def flush():
        if batch:
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as t:
                for name, f in batch:
                    t.add(f, arcname=name, recursive=False)
            ask("PUT", f"/projects/{sid}/files/?unpack=1", raw=buf.getvalue())
            batch.clear()
    for name, f in files:
        n = os.stat(f).st_size
        if n > PART // 2:
            to = f"/projects/{sid}/files/{urllib.parse.quote(name)}"
            with open(f, "rb") as h:
                at = 0
                while piece := h.read(PART):
                    ask("PUT", f"{to}?at={at}", raw=piece)
                    at += len(piece)
            continue
        if size + n > PART // 2:
            flush()
            size = 0
        batch.append((name, f))
        size += n + 1024
    flush()


def use(sid, tool, args):
    """Use one of the workshop's tools and wait for its answer: whether it went well, and what it said."""
    got = ask("POST", f"/projects/{sid}/steps", {"tool": tool, "args": args})
    while not got["done"]:
        got = ask("GET", f"/projects/{sid}/steps/{got['step']}")
    return got["ok"], got["text"]


def have_tested(brief, folder, files, checks=(), known=None, began=lambda p: None, tell=lambda said: None, stopped=lambda: False, wait=True):
    """What an add-on's one button does: send what is open in the program, have SimFabric test it, and wait for what it found.

    `folder`: the add-on's own folder in the project, emptied first so a part that is gone here is gone there. `checks`: tests
    to register, as the workshop's `check` tool takes them. `known`: the project this design had last time. `began(project)`
    is told which project it is, before anything is sent. `wait` off: back as soon as the test has started."""
    p = None
    if known:
        try:
            p = ask("GET", f"/projects/{urllib.parse.quote(known, safe='')}")
        except Trouble as ex:
            if ex.code != 404:                   # deleted, or another account's: this one starts its own
                raise
    if p and p["status"] == "testing":
        raise Trouble(f"SimFabric is still testing it: {p['url']}")
    if not p and len(brief.strip()) < 3:
        raise Trouble("that project is gone: say what it is, to start another")
    again, p = bool(p), p or ask("POST", "/projects", {"brief": brief})
    began(p)
    sid = p["id"]
    tell("Sending it…")
    if again:
        ok, said = use(sid, "run", {"command": f"rm -rf -- '{folder}'"})
        if not ok:
            raise Trouble(said)
    send(sid, [(f"{folder}/{name}", f) for name, f in files])
    for c in checks:
        tell(f"Checking: {c['claim']}")
        use(sid, "check", c)                     # one that fails is a finding, not trouble
    tell("SimFabric is testing it. This takes minutes…")
    p = ask("POST", f"/projects/{sid}/test?last=1")
    if not wait:
        return p
    while p["status"] == "testing":
        if stopped():
            raise Trouble(f"The test goes on in SimFabric: {p['url']}")
        p = ask("GET", f"/projects/{sid}?wait=20")
    if p["test_failed"] or not p["tested_at"]:
        raise Trouble("The test could not be finished, through no fault of the design: try again.")
    return p


def mark(c):
    """A check's result in one or two words."""
    if c["status"] == "pass":
        return {"proven": "Proven", "weak": "Weak", "untested": "Untested"}.get(c["strength"], "Held")
    return {"fail": "Failed", "warn": "Warning", "error": "Broke", "open": "Not proven", "skip": "Skipped"}.get(c["status"], c["status"])


def found(p):
    """What a test found, in one sentence."""
    ran = [c for c in p["checks"] if c["status"] not in ("open", "skip")]
    if not ran:
        return "No checks ran, so nothing is proven."
    held = sum(c["status"] in ("pass", "warn") for c in ran)
    warned = sum(c["status"] == "warn" for c in ran)
    return f"{held} of {len(ran)} checks held{f', {warned} with a warning' if warned else ''}. Simulated, never built."


class Job:
    """One piece of work an add-on does behind its program's back. Only this class touches the network thread; the program
    looks at the fields when it draws, and takes `began` (a new project's id) to keep in the design."""

    def __init__(self):
        self.busy = self.stop = False
        self.said = self.trouble = self.code = ""
        self.project = self.began = None

    def start(self, f):
        def go():
            try:
                f()
            except Trouble as ex:
                self.trouble = str(ex)
            except OSError as ex:
                self.trouble = f"SimFabric could not be reached: {getattr(ex, 'reason', ex)}"
            except Exception as ex:                          # a thread's crash is otherwise seen by nobody
                self.trouble = f"Something went wrong here: {type(ex).__name__}: {ex}"
            finally:
                self.busy, self.said, self.code = False, "", ""
        if self.busy:
            return
        self.busy, self.stop, self.trouble = True, False, ""
        threading.Thread(target=go, daemon=True).start()

    def sign_in(self, open_page):
        def show(where, code):
            self.code, self.said = code, "Check that the page shows this code, and sign in there"
            open_page(where)
        self.start(lambda: sign_in(show, lambda: self.stop))

    def test(self, brief, folder, parts, known=None):
        """`parts`: (file name, what is in it)."""
        def go():
            with tempfile.TemporaryDirectory(prefix="simfabric-") as keep:
                files = []
                for name, data in parts:
                    (Path(keep) / name).write_bytes(data)
                    files.append((name, Path(keep) / name))
                self.project = have_tested(brief, folder, files, known=known, tell=lambda said: setattr(self, "said", said),
                                           began=lambda p: setattr(self, "began", p["id"]), stopped=lambda: self.stop)
        self.project = None
        self.start(go)


# ---- parts
def stl(triangles) -> bytes:
    """A binary STL in millimetres, of triangles: three (x, y, z) each, seen from outside anticlockwise. Empty for none."""
    out = []
    for a, b, c in triangles:
        u, v = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
        n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        size = (n[0] ** 2 + n[1] ** 2 + n[2] ** 2) ** 0.5 or 1.0
        out.append(struct.pack("<12fH", n[0] / size, n[1] / size, n[2] / size, *a, *b, *c, 0))
    return b"SimFabric, millimetres".ljust(80) + struct.pack("<I", len(out)) + b"".join(out) if out else b""


def named(names, end=".stl"):
    """A file name for each of these, no two the same even where capitals are not told apart."""
    out, had = [], set()
    for name in names:
        base = re.sub(r"[^\w.-]+", "_", name or "").strip("._") or "part"
        one, n = base, 2
        while one.lower() in had:
            one, n = f"{base}_{n}", n + 1
        had.add(one.lower())
        out.append(one + end)
    return out


UNITS = {"micron": 0.001, "millimeter": 1.0, "centimeter": 10.0, "inch": 25.4, "foot": 304.8, "meter": 1000.0}


def from_3mf(path):
    """The parts on a 3MF's plate, where they stand, each as (name, STL): what slicers save (their files split over several
    models included). What is there only to change the slicing (a modifier, a support blocker) is left out."""
    core, prod = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}", "{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}"
    whole = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0)

    def moved(m, p):
        return tuple(sum(p[r] * m[3 * r + c] for r in range(3)) + m[9 + c] for c in range(3))

    def matrix(said):
        return tuple(float(x) for x in said.split()) if said else whole

    def after(m, then):                                      # `m` first, then `then`: 3MF writes points as rows
        rows = [tuple(sum(m[3 * r + k] * then[3 * k + c] for k in range(3)) for c in range(3)) for r in range(3)]
        return (*rows[0], *rows[1], *rows[2], *moved(then, m[9:]))
    try:
        with zipfile.ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist()) > 1_000_000_000:
                raise Trouble(f"{path} is too large")
            names = {n.lower(): n for n in z.namelist()}
            models, called, skip = {}, {}, set()

            def model(at):
                at = at.lstrip("/")
                if at not in models:
                    root = ET.fromstring(z.read(names[at.lower()]))
                    models[at] = root, {o.get("id"): o for o in root.iter(core + "object")}, UNITS[root.get("unit", "millimeter")]
                return at, models[at]
            for config in ("metadata/model_settings.config", "metadata/slic3r_pe_model.config"):
                if config in names:                          # what the slicer calls each part, and which of them are not parts
                    for o in ET.fromstring(z.read(names[config])).iter("object"):
                        for x in o.findall("metadata"):
                            if x.get("key") == "name":
                                called[o.get("id")] = x.get("value")
                        for part in o.findall("part"):
                            if part.get("subtype", "normal_part") != "normal_part":
                                skip.add((o.get("id"), part.get("id")))
                        for v in o.findall("volume"):
                            kinds = {x.get("key"): x.get("value") for x in v.findall("metadata")}
                            if kinds.get("modifier") == "1" or kinds.get("volume_type", "ModelPart") != "ModelPart":
                                skip.add((o.get("id"), int(v.get("firstid")), int(v.get("lastid"))))

            def faces(at, oid, m, top, deep=0):
                at, (_, objects, _) = model(at)
                o = objects[oid]
                if deep > 20:
                    raise Trouble(f"{path} holds itself")
                mesh = o.find(core + "mesh")
                if mesh is not None:
                    points = [moved(m, (float(v.get("x")), float(v.get("y")), float(v.get("z")))) for v in mesh.iter(core + "vertex")]
                    det = m[0] * (m[4] * m[8] - m[5] * m[7]) - m[1] * (m[3] * m[8] - m[5] * m[6]) + m[2] * (m[3] * m[7] - m[4] * m[6])
                    out = [s for s in skip if s[0] == top and len(s) == 3]
                    for i, t in enumerate(mesh.iter(core + "triangle")):
                        if any(first <= i <= last for _, first, last in out):
                            continue
                        a, b, c = (points[int(t.get(k))] for k in ("v1", "v2", "v3"))
                        yield (a, c, b) if det < 0 else (a, b, c)
                for c in o.iter(core + "component"):
                    if deep == 0 and (top, c.get("objectid")) in skip:
                        continue
                    yield from faces(c.get(prod + "path") or at, c.get("objectid"), after(matrix(c.get("transform")), m), top, deep + 1)
            start = next((names[n] for n in ("3d/3dmodel.model",) if n in names), None)
            if not start:
                raise Trouble(f"{path} is not a 3MF with parts in it")
            at, (root, objects, unit) = model(start)
            scale = (unit, 0, 0, 0, unit, 0, 0, 0, unit, 0, 0, 0)
            out = []
            for item in root.iter(core + "item"):
                if item.get("printable") == "0":
                    continue
                oid = item.get("objectid")
                data = stl(faces(item.get(prod + "path") or at, oid, after(matrix(item.get("transform")), scale), oid))
                if data:
                    inside = objects.get(oid)
                    out.append((called.get(oid) or (inside.get("name") if inside is not None else None) or "part", data))
    except (zipfile.BadZipFile, ET.ParseError, KeyError, IndexError, ValueError, TypeError) as ex:
        raise Trouble(f"{path} could not be read as a 3MF ({type(ex).__name__})")
    if not out:
        raise Trouble(f"{path} has no parts on its plate")
    return list(zip(named(re.sub(r"(?i)\.(stl|step|stp|obj|3mf)$", "", n) for n, _ in out), (d for _, d in out)))


# ---- commands
def login(a):
    sign_in(lambda where, code: print(f"Open this page, check that it shows the code {code}, and sign in:\n\n  {where}\n", flush=True))
    print("Signed in.")
    return 0


def logout(a):
    s = _saved()
    if s:
        try:
            _send("POST", "/console/auth/logout", {}, s["access_token"]).close()
        except urllib.error.URLError:
            pass
        HOME.unlink(missing_ok=True)
    print("Signed out.")
    return 0


def new(a):
    if HERE.exists() and not a.again:
        raise Trouble(f"this folder already has a project ({HERE}); --again starts another")
    p = ask("POST", "/projects", {"brief": a.brief})
    HERE.write_text(json.dumps({"project": p["id"]}) + "\n")
    print(f"{p['id']}\n{p['url']}")
    return 0


def private(p: Path) -> bool:
    """Files that hold keys are never sent, asked for or not."""
    return p.name.startswith(".env") or p.suffix in (".pem", ".key", ".p12", ".pfx") or p.name.startswith("id_rsa") or p.name.startswith("id_ed25519")


def chosen(paths):
    root, out = Path.cwd().resolve(), []
    known = None
    try:                                         # in a git repository, what git would keep
        r = subprocess.run(["git", "ls-files", "-coz", "--exclude-standard"], capture_output=True, text=True)
        known = {Path(x) for x in r.stdout.split("\0") if x} if r.returncode == 0 else None
    except OSError:
        pass
    for given in paths or ["."]:
        p = Path(given)
        if not p.exists():
            raise Trouble(f"there is no {given}")
        for f in [p] if p.is_file() else sorted(p.rglob("*")):
            if not f.is_file() or f.is_symlink():
                continue
            try:
                rel = f.resolve().relative_to(root)
            except ValueError:
                raise Trouble(f"{given} is outside this folder")
            if SKIP & set(rel.parts) or private(rel) or (known is not None and not p.is_file() and rel not in known):
                continue
            out.append(rel)
    return sorted(set(out))


def push(a):
    sid, files = project(a), chosen(a.paths)
    if not files:
        raise Trouble("nothing to send")
    send(sid, [(f.as_posix(), f) for f in files])
    print(f"Sent {len(files)} files.")
    return 0


def _step(sid, tool, args):
    ok, said = use(sid, tool, args)
    print(said)
    return 0 if ok else 1


def run(a):
    command = a.command[1:] if a.command[:1] == ["--"] else a.command
    if not command:
        raise Trouble("say what to run: simfabric run -- python3 check.py")
    return _step(project(a), "run", {"command": " ".join(command)})


def step(a):
    try:
        args = json.loads(a.args)
    except ValueError:
        raise Trouble("the tool's arguments must be JSON")
    return _step(project(a), a.tool, args)


def show(p):
    print(f"{p['title'] or p['id']}: {p['status']}\n{p['url']}")
    if not p["tested_at"]:
        print("Not tested by SimFabric yet, so nothing is proven.")
    elif p["changed_since_test"]:
        print("Changed since it was last tested.")
    for c in p["checks"]:
        mark = c["status"] + (f", {c['strength']}" if c["strength"] not in (None, "platform") and c["status"] in ("pass", "warn") else "")
        print(f"  [{mark}] {c['claim'] or c['id']}" + (f"\n      {c['why']}" if c["why"] else ""))


def status(a):
    p = ask("GET", f"/projects/{project(a)}")
    print(json.dumps(p, indent=1)) if a.json else show(p)
    return 0


def test(a):
    sid = project(a)
    p = ask("POST", f"/projects/{sid}/test")
    while p["status"] == "testing":
        p = ask("GET", f"/projects/{sid}?wait=40")
    return judged(p, a)


def markdown(p):
    """What a test found, for a page that shows Markdown."""
    def cell(x):
        return re.sub(r"\s+", " ", str(x or "")).replace("\\", "\\\\").replace("|", "\\|").replace("<", "&lt;")
    rows = [f"| {mark(c)} | {cell(c['claim'] or c['id'])} | {cell(c['why'])[:300]} |" for c in p["checks"]]
    head = found(p) if p["tested_at"] and not p["test_failed"] else "The test could not be finished, so nothing is proven."
    return "\n".join([f"### SimFabric: {cell(p['title'] or p['id'])}", "", head, "", *(["| Result | Check | Why |", "|---|---|---|", *rows, ""] if rows else []),
                      f"[See it on SimFabric]({p['url']})", ""])


def judged(p, a):
    print(json.dumps(p, indent=1)) if a.json else show(p)
    if a.summary:
        with open(a.summary, "a", encoding="utf-8") as f:
            f.write(markdown(p))
    if p["test_failed"] or not p["tested_at"]:
        print("The test could not be finished: try again.", file=sys.stderr)
        return 2
    ran = [c for c in p["checks"] if c["status"] not in ("open", "skip")]
    if not ran:
        print("No checks ran, so nothing is proven.", file=sys.stderr)
        return 2
    bad = [c for c in ran if c["status"] not in ("pass", "warn") or (a.strict and c["strength"] not in ("proven", "platform"))]
    return 1 if bad else 0


def check(a):
    """Parts as they are, with no project set up by hand: this folder's project is used, or started from --brief."""
    known = a.project or os.environ.get("SIMFABRIC_PROJECT") or (json.loads(HERE.read_text()).get("project") if HERE.is_file() else None)
    if not known and not a.brief:
        raise Trouble("say what it is and what it must do: simfabric check part.stl --brief \"a shelf bracket for 5 kg\"")
    with tempfile.TemporaryDirectory(prefix="simfabric-") as keep:
        parts = []
        for given in a.files:
            f = Path(given)
            if not f.is_file():
                raise Trouble(f"there is no file {given}")
            if private(f):
                raise Trouble(f"{given} looks like a key, so it is not sent")
            if f.suffix.lower() == ".3mf":
                for i, (name, data) in enumerate(from_3mf(f)):
                    at = Path(keep) / f"{len(parts)}-{i}"
                    at.write_bytes(data)
                    parts.append((name[:-4], ".stl", at))
            else:
                parts.append((f.stem, f.suffix.lower(), f))
        names = [n + end for n, (_, end, _) in zip(named((n for n, _, _ in parts), ""), parts)]

        def began(p):
            if not known or p["id"] != known:
                HERE.write_text(json.dumps({"project": p["id"]}) + "\n")
        p = have_tested(a.brief or "", "from_files", [(n, at) for n, (_, _, at) in zip(names, parts)], known=known, began=began,
                        tell=lambda said: print(said, file=sys.stderr, flush=True))
    return judged(p, a)


def pull(a):
    sid = project(a)
    path = f"/projects/{sid}/files/{urllib.parse.quote(a.path)}" if a.path else f"/projects/{sid}/pack"
    to = Path(a.output or (Path(a.path).name if a.path else "simfabric.zip"))
    if to.exists() and not a.force:
        raise Trouble(f"{to} is already here; --force replaces it")
    with call("GET", path) as r, open(to, "wb") as f:
        while piece := r.read(1 << 20):
            f.write(piece)
    print(to)
    return 0


def listed(a):
    for p in ask("GET", "/projects")["projects"]:
        print(f"{p['id']}  {p['status']:8} {p['title'] or p['brief'][:60]}")
    return 0


def stop(a):
    ask("POST", f"/projects/{project(a)}/stop")
    print("Stopped. Its files are kept.")
    return 0


def main(argv=None):
    top = argparse.ArgumentParser(prog="simfabric", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    top.add_argument("--project", help="a project's id, in place of this folder's")
    sub = top.add_subparsers(dest="what", required=True, metavar="command")

    def add(name, f, *args):
        p = sub.add_parser(name)
        p.set_defaults(f=f)
        for names, how in args:
            p.add_argument(*names, **how)
    yes = {"action": "store_true"}
    add("login", login)
    add("logout", logout)
    add("new", new, (["brief"], {}), (["--again"], yes))
    add("push", push, (["paths"], {"nargs": "*"}))
    add("run", run, (["command"], {"nargs": argparse.REMAINDER}))
    add("step", step, (["tool"], {}), (["args"], {"nargs": "?", "default": "{}"}))
    result = ((["--strict"], yes), (["--json"], yes), (["--summary"], {"metavar": "FILE"}))
    add("test", test, *result)
    add("check", check, (["files"], {"nargs": "+"}), (["--brief"], {}), *result)
    add("status", status, (["--json"], yes))
    add("pull", pull, (["path"], {"nargs": "?"}), (["-o", "--output"], {}), (["--force"], yes))
    add("list", listed)
    add("stop", stop)
    a = top.parse_args(argv)
    try:
        return a.f(a)
    except Trouble as ex:
        print(f"simfabric: {ex}", file=sys.stderr)
    except urllib.error.URLError as ex:
        print(f"simfabric: could not reach {SITE}: {ex.reason}", file=sys.stderr)
    except KeyboardInterrupt:
        pass
    return 2


if __name__ == "__main__":
    sys.exit(main())
