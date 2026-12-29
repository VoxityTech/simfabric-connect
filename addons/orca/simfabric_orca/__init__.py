"""SimFabric in OrcaSlicer 2.5 and later. Plugins, SimFabric, Run opens a panel: it sends the parts on the plate as they stand
there, and has SimFabric test them. Nothing is sent before the button is pressed.

OrcaSlicer draws the panel (`PAGE`) and calls `heard` on its own thread. The network and the browser wait on another
(`simfabric.Job`), which never touches the model."""
import json
import threading
import webbrowser

import orca

from . import simfabric

simfabric.CLIENT, simfabric.AGENT = "fabric-addon", "simfabric-orca"
MOST = 200
PAGE = """<!doctype html><meta charset="utf-8"><style>
body{padding:14px;line-height:1.45} textarea{width:100%;box-sizing:border-box;min-height:5em;resize:vertical} button{margin:8px 8px 0 0}
.quiet{color:var(--orca-muted)} #code{font-size:1.5em;letter-spacing:.08em} li{margin:8px 0} ul{padding:0;list-style:none} [hidden]{display:none!important}
</style><div id="out" hidden><p>Have SimFabric test your parts before you print them.</p><button id="in">Sign in</button></div>
<div id="on" hidden><label for="brief">What is it, and what must it do?</label><textarea id="brief" maxlength="4000"></textarea>
<button id="test">Test in SimFabric</button><p class="quiet">Sends each part on the plate, in millimetres.</p></div>
<p id="code"></p><p id="said" role="status"></p><div id="found" hidden><p><b id="sum"></b></p><ul id="checks"></ul></div>
<div id="kept" hidden><button id="see">Open on SimFabric</button><button id="other">Start another design</button></div><script>
const $ = id => document.getElementById(id), tell = what => orca.postMessage({ what, brief: $('brief').value })
for (const [id, what] of [['in', 'sign_in'], ['test', 'test'], ['see', 'see'], ['other', 'other']]) $(id).onclick = () => tell(what)
let filled = null
orca.onMessage(s => {
  $('out').hidden = s.here; $('on').hidden = !s.here; $('in').disabled = $('test').disabled = $('other').disabled = s.busy
  if (filled !== s.filled) { filled = s.filled; $('brief').value = s.brief }
  $('code').textContent = s.code; $('said').textContent = s.said; $('kept').hidden = !s.project
  $('found').hidden = !s.found; $('sum').textContent = s.found
  $('checks').replaceChildren(...s.checks.map(([mark, claim]) => { const li = document.createElement('li'), b = document.createElement('b'); b.textContent = mark + ': '; li.append(b, claim); return li }))
})
tell('hello'); setInterval(() => tell('hello'), 1000)
</script>"""


def parts():
    """Each copy of each object on the plates, as it stands there: (name, STL). What is not
    to be printed, and what only steers the slicing, is left out."""
    out = []
    for obj in orca.host.model().objects():
        for place in obj.instances():
            if not (obj.printable and place.printable):
                continue
            faces = []
            for vol in obj.volumes():
                if not vol.is_model_part():
                    continue
                mesh, m = vol.mesh(), place.matrix() @ vol.matrix()
                at = [tuple(m[r][0] * x + m[r][1] * y + m[r][2] * z + m[r][3] for r in range(3)) for x, y, z in (mesh.vertex(i) for i in range(mesh.vertex_count()))]
                turned = (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
                          + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0])) < 0              # mirrored: its faces would point inwards
                for a, b, c in (mesh.triangle(i) for i in range(mesh.triangle_count())):
                    faces.append((at[a], at[c], at[b]) if turned else (at[a], at[b], at[c]))
            data = simfabric.stl(faces)
            if data:
                out.append((obj.name.rsplit(".", 1)[0] if obj.name.lower().endswith((".stl", ".step", ".stp", ".obj", ".3mf")) else obj.name, data))
    return list(zip(simfabric.named(n for n, _ in out), (d for _, d in out)))


def ids():
    """The objects on the plates, to tell a project just saved from another one opened."""
    return [obj.id() for obj in orca.host.model().objects()]


class Test(orca.script.ScriptPluginCapabilityBase):
    def __init__(self):
        super().__init__()
        self.job, self.panel = simfabric.Job(), None
        self.unsaved, self.path, self.sent, self.filled = {}, "", None, 0

    def get_name(self):
        return "Test in SimFabric"

    def config(self):
        try:
            return json.loads(self.get_config() or "{}").get("designs") or {}
        except (ValueError, AttributeError):
            return {}

    def kept(self):
        """Which design the open project belongs to, and what was said of it. A project never saved has it only until
        OrcaSlicer closes."""
        return self.config().get(self.path) or {} if self.path else self.unsaved

    def keep(self, path, **what):
        if not path:
            self.unsaved = {**self.unsaved, **what}
            return
        kept = self.config()
        new = {**(kept.pop(path, None) or {}), **what}
        self.save_config(json.dumps({"designs": dict([*kept.items(), (path, new)][-MOST:])}))

    def look(self):
        """Another project may have come to the front, or this one been saved under a name."""
        path = orca.host.plater().project_path() or ""
        if path != self.path:
            if not self.path and self.unsaved and path not in self.config() and self.unsaved.get("ids") == ids():
                self.keep(path, **self.unsaved)
            if self.sent == self.path and self.unsaved.get("ids") == ids():
                self.sent = path
            self.unsaved, self.path, self.filled = {}, path, self.filled + 1

    def execute(self):
        if self.panel is not None and self.panel.is_open():
            self.panel.show()
        else:
            self.panel = orca.host.ui.create_dock_panel(html=PAGE, title="SimFabric", width=340, height=560, on_message=self.heard, on_close=self.shut, dock="right")
        return orca.ExecutionResult.success("")

    def shut(self):
        self.job.stop, self.panel = True, None

    def heard(self, said):
        self.look()
        job, what, brief = self.job, said.get("what"), str(said.get("brief") or "").strip()
        if what == "sign_in":
            job.sign_in(webbrowser.open)
        elif what == "see":
            address = f"{simfabric.SITE}/s/{self.kept().get('project')}"
            threading.Thread(target=lambda: webbrowser.open(address), daemon=True).start()
        elif what == "other" and not job.busy:
            self.keep(self.path, project=None, brief="")
            job.project, job.trouble, self.filled = None, "", self.filled + 1
        elif what == "test" and not job.busy:
            self.test(brief)
        if job.began:
            began, job.began = job.began, None
            self.keep(self.sent, project=began)
        self.show()

    def test(self, brief):
        self.job.trouble = ""
        if len(brief) < 3:
            self.job.trouble = "Say what it is first."
            return
        try:
            files = parts()
        except Exception as ex:                    # OrcaSlicer writes a plugin's error in its log, where nobody looks
            self.job.trouble = f"OrcaSlicer could not hand over the plate: {ex}"
            return
        if not files or len(files) > MOST:
            self.job.trouble = "There is nothing on the plate." if not files else f"There are {len(files)} parts, and {MOST} can be sent."
            return
        self.sent = self.path
        self.keep(self.path, brief=brief, ids=ids())
        self.job.test(brief, "from_orca", files, known=self.kept().get("project"))

    def show(self):
        job, kept, p = self.job, self.kept(), self.job.project if self.sent == self.path else None
        if self.panel is not None and self.panel.is_open():
            self.panel.post({"here": simfabric.signed_in(), "busy": job.busy, "code": job.code, "said": job.trouble or job.said, "project": bool(kept.get("project")),
                             "filled": self.filled, "brief": kept.get("brief") or "", "found": simfabric.found(p) if p else "",
                             "checks": [[simfabric.mark(c), c["claim"] or c["id"]] for c in p["checks"]] if p else []})

    def on_unload(self):
        self.job.stop = True


@orca.plugin
class SimFabric(orca.base):
    def register_capabilities(self):
        kept = simfabric.HOME
        orca.request_permissions(fs_read=[str(kept)], threading=True)
        orca.register_capability(Test)
