# SPDX-License-Identifier: GPL-3.0-or-later
"""SimFabric in Blender: View3D > Sidebar > SimFabric. One button sends what is visible, each object as one part, and has
SimFabric test it; what it found is listed there, with the address where it can be seen.

Nothing is sent before the button is pressed. The work is in `simfabric.py`, the same file as the command line; here is only
Blender's side. Blender's data is read on its main thread, and the network waits on another."""
import re
import struct
import tempfile
import threading
import webbrowser
from pathlib import Path

import bpy
import numpy as np

from . import simfabric

simfabric.CLIENT, simfabric.AGENT = "fabric-addon", "simfabric-blender"
FOLDER, MOST = "from_blender", 200
job = {"busy": False, "said": "", "trouble": "", "code": "", "project": None, "began": None, "scene": "", "stop": False}


def parts(context):
    return [o for o in context.visible_objects if o.type in {"MESH", "CURVE", "SURFACE", "FONT", "META"}]


def stl(obj, depsgraph, mm) -> bytes:
    """One object as it is seen, modifiers and all, in millimetres where it stands. Empty when it has no faces."""
    seen = obj.evaluated_get(depsgraph)
    mesh = seen.to_mesh()
    if mesh is None:
        return b""
    try:
        mesh.calc_loop_triangles()
        n = len(mesh.loop_triangles)
        if not n:
            return b""
        at, tri = np.empty(len(mesh.vertices) * 3, "f4"), np.empty(n * 3, "i4")
        mesh.vertices.foreach_get("co", at)
        mesh.loop_triangles.foreach_get("vertices", tri)
        world = np.array(obj.matrix_world)
        at = (at.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3]) * mm
        tri = tri.reshape(-1, 3)
        if np.linalg.det(world[:3, :3]) < 0:                # mirrored: its faces would point inwards
            tri = tri[:, ::-1]
    finally:
        seen.to_mesh_clear()
    out = np.zeros(n, np.dtype([("normal", "<f4", 3), ("at", "<f4", (3, 3)), ("extra", "<u2")]))
    out["at"] = at[tri]
    normal = np.cross(out["at"][:, 1] - out["at"][:, 0], out["at"][:, 2] - out["at"][:, 0])
    out["normal"] = normal / np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
    return b"SimFabric, millimetres".ljust(80) + struct.pack("<I", n) + out.tobytes()


def named(objects):
    """A file name for each, no two the same."""
    out, had = [], set()
    for o in objects:
        base = re.sub(r"[^\w.-]+", "_", o.name).strip("._") or "part"
        name, n = base, 2
        while name.lower() in had:
            name, n = f"{base}_{n}", n + 1
        had.add(name.lower())
        out.append((f"{name}.stl", o))
    return out


def _redraw():
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == "VIEW_3D":
                a.tag_redraw()


def _tick():
    """On Blender's own thread: the project is written into the scene, and the panel drawn again."""
    if job["began"]:
        scene = bpy.data.scenes.get(job["scene"])
        if scene:
            scene.simfabric_project = job["began"]
        job["began"] = None
    _redraw()
    return 0.5 if job["busy"] else None


def _work(f):
    def go():
        try:
            f()
        except simfabric.Trouble as ex:
            job["trouble"] = str(ex)
        except OSError as ex:
            job["trouble"] = f"SimFabric could not be reached: {getattr(ex, 'reason', ex)}"
        except Exception as ex:                             # a thread's crash is otherwise seen by nobody
            job["trouble"] = f"Something went wrong here: {type(ex).__name__}: {ex}"
        finally:
            job.update(busy=False, said="", code="")
    job.update(busy=True, stop=False, trouble="")
    threading.Thread(target=go, daemon=True).start()
    bpy.app.timers.register(_tick, first_interval=0.2)


class SIMFABRIC_OT_sign_in(bpy.types.Operator):
    bl_idname, bl_label = "simfabric.sign_in", "Sign in"
    bl_description = "Opens SimFabric in your browser"

    @classmethod
    def poll(cls, context):
        return not job["busy"]

    def execute(self, context):
        if not bpy.app.online_access:
            self.report({"ERROR"}, "Turn on Allow Online Access in Preferences, System")
            return {"CANCELLED"}

        def show(where, code):
            job.update(code=code, said="Check that the page shows this code, and sign in there")
            webbrowser.open(where)
        _work(lambda: simfabric.sign_in(show, lambda: job["stop"]))
        return {"FINISHED"}


class SIMFABRIC_OT_test(bpy.types.Operator):
    bl_idname, bl_label = "simfabric.test", "Test in SimFabric"
    bl_description = "Sends each visible object as one part and has SimFabric test them. The first time, this starts a design in your account"

    @classmethod
    def poll(cls, context):
        return not job["busy"]

    def execute(self, context):
        scene, brief = context.scene, context.scene.simfabric_brief.strip()
        if not bpy.app.online_access:
            self.report({"ERROR"}, "Turn on Allow Online Access in Preferences, System")
            return {"CANCELLED"}
        if len(brief) < 3:
            self.report({"ERROR"}, "Say what it is first")
            return {"CANCELLED"}
        chosen = named(parts(context))
        if not chosen or len(chosen) > MOST:
            self.report({"ERROR"}, "Nothing is visible to send" if not chosen else f"{len(chosen)} objects are visible, and {MOST} can be sent: hide what is not part of it")
            return {"CANCELLED"}
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")          # what is being edited is not in the mesh yet
        mm = (scene.unit_settings.scale_length if scene.unit_settings.system != "NONE" else 1.0) * 1000
        depsgraph, keep = context.evaluated_depsgraph_get(), tempfile.TemporaryDirectory(prefix="simfabric-")
        files = []
        for name, o in chosen:
            data = stl(o, depsgraph, mm)
            if data:
                (Path(keep.name) / name).write_bytes(data)
                files.append((name, Path(keep.name) / name))
        if not files:
            keep.cleanup()
            self.report({"ERROR"}, "Nothing visible has a surface")
            return {"CANCELLED"}
        known = scene.simfabric_project or None
        job.update(scene=scene.name, project=None)

        def go():
            try:
                job["project"] = simfabric.have_tested(brief, FOLDER, files, known=known, tell=lambda said: job.update(said=said),
                                                       began=lambda p: job.update(began=p["id"]), stopped=lambda: job["stop"])
            finally:
                keep.cleanup()
        _work(go)
        return {"FINISHED"}


class SIMFABRIC_OT_open(bpy.types.Operator):
    bl_idname, bl_label = "simfabric.open", "Open on SimFabric"
    bl_description = "See the design and everything that was tested, in your browser"

    def execute(self, context):
        webbrowser.open(f"{simfabric.SITE}/s/{context.scene.simfabric_project}")
        return {"FINISHED"}


class SIMFABRIC_PT_panel(bpy.types.Panel):
    bl_idname, bl_label = "SIMFABRIC_PT_panel", "SimFabric"
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "SimFabric"

    def draw(self, context):
        col, scene = self.layout.column(), context.scene
        wide = max(20, int(context.region.width / context.preferences.system.ui_scale / 7)) if context.region else 40

        def words(text, icon="NONE", to=col):
            line, lines, most = "", [], wide - (6 if icon != "NONE" else 0) - (0 if to is col else 4)
            to = to.column(align=True)
            to.scale_y = 0.75
            for w in str(text).split():
                if line and len(line) + len(w) >= most:
                    lines.append(line)
                    line = ""
                line = f"{line} {w}".strip()
            for i, x in enumerate([*lines, line]):
                to.label(text=x, icon=icon if i == 0 else ("BLANK1" if icon != "NONE" else "NONE"))
        if not simfabric.signed_in():
            words("Have SimFabric test your parts before you build them.")
            col.operator("simfabric.sign_in", icon="URL")
        else:
            col.prop(scene, "simfabric_brief", text="", placeholder="What is it, and what must it do?")
            col.operator("simfabric.test", icon="PLAY")
            n = len(parts(context))
            words(f"Sends {n} visible object{'' if n == 1 else 's'}, each as one part. 1 Blender unit is "
                  f"{(scene.unit_settings.scale_length if scene.unit_settings.system != 'NONE' else 1.0) * 1000:g} mm.")
        if job["code"]:
            col.label(text=job["code"], icon="KEYINGSET")
        if job["said"]:
            words(job["said"], "SORTTIME")
        if job["trouble"]:
            words(job["trouble"], "ERROR")
        p = job["project"]
        if p and p["id"] == scene.simfabric_project:
            box = col.box()
            words(simfabric.found(p), to=box)
            for c in p["checks"]:
                words(f"{simfabric.mark(c)}: {c['claim'] or c['id']}", {"fail": "CANCEL", "error": "CANCEL", "pass": "CHECKMARK", "warn": "ERROR"}.get(c["status"], "QUESTION"), box)
        if scene.simfabric_project:
            col.operator("simfabric.open", icon="URL")


CLASSES = (SIMFABRIC_OT_sign_in, SIMFABRIC_OT_test, SIMFABRIC_OT_open, SIMFABRIC_PT_panel)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.simfabric_brief = bpy.props.StringProperty(name="What it is", description="What it is and what it must do, in plain words", maxlen=4000)
    bpy.types.Scene.simfabric_project = bpy.props.StringProperty(name="SimFabric project", options={"HIDDEN"})


def unregister():
    job["stop"] = True
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    del bpy.types.Scene.simfabric_brief, bpy.types.Scene.simfabric_project
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
