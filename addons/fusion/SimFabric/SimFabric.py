"""SimFabric in Fusion: Utilities > Add-Ins > Test in SimFabric. Sends each visible solid body as an STL and the whole
design as STEP, has SimFabric test them, and says what it found.

Fusion's own calls are only made on its main thread. The network waits on another, which speaks to the first through one
custom event. The work is in `workshop_client.py`, the same file as the command line."""
import json
import os
import re
import sys
import tempfile
import threading
import traceback
import webbrowser

import adsk.core
import adsk.fusion

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import workshop_client as simfabric      # `simfabric.py` under another name: beside SimFabric.py, a Mac or Windows would take them for one file
finally:
    sys.path.pop(0)

simfabric.CLIENT, simfabric.AGENT = "fabric-addon", "simfabric-fusion"
COMMAND, EVENT, PANEL = "simfabricTest", "simfabricSaid", "SolidScriptsAddinsPanel"
FOLDER, MOST, GROUP = "from_fusion", 200, "SimFabric"
app = ui = said = None
handlers, stop_now, busy = [], threading.Event(), threading.Lock()


def guarded(f):
    def g(self, args):
        try:
            f(self, args)
        except Exception:
            ui.messageBox("Something went wrong in the SimFabric add-in:\n\n" + traceback.format_exc(limit=3), "SimFabric")
    return g


def bodies(design):
    """Every visible solid where it stands in the design."""
    root = design.rootComponent
    out = [b for b in root.bRepBodies if b.isVisible and b.isSolid]
    for o in root.allOccurrences:
        if o.isVisible:
            out += [b for b in o.bRepBodies if b.isVisible and b.isSolid]
    return out


def exported(design, folder):
    files, had, out = [], set(), design.exportManager
    for b in bodies(design):
        base = re.sub(r"[^\w.-]+", "_", f"{b.assemblyContext.name}_{b.name}" if b.assemblyContext else b.name).strip("._") or "part"
        name, n = base, 2
        while name.lower() in had:
            name, n = f"{base}_{n}", n + 1
        had.add(name.lower())
        at = os.path.join(folder, name + ".stl")
        o = out.createSTLExportOptions(b, at)
        o.meshRefinement = adsk.fusion.MeshRefinementSettings.MeshRefinementMedium
        o.unitType = adsk.fusion.DistanceUnits.MillimeterDistanceUnits
        o.sendToPrintUtility = False
        if not out.execute(o) or not os.path.exists(at):
            raise simfabric.Trouble(f"Fusion could not export {b.name}")
        files.append((name + ".stl", at))
    at = os.path.join(folder, "design.step")
    if out.execute(out.createSTEPExportOptions(at)) and os.path.exists(at):
        files.append(("design.step", at))
    return files


def tell(kind, **more):
    """From the other thread to Fusion's own."""
    app.fireCustomEvent(EVENT, json.dumps({"kind": kind, **more}))


def work(brief, files, known, keep, document):
    try:
        if not simfabric.signed_in():
            simfabric.sign_in(lambda where, code: tell("code", where=where, code=code), stop_now.is_set)
        p = simfabric.have_tested(brief, FOLDER, files, known=known, stopped=stop_now.is_set,
                                  began=lambda p: tell("began", project=p["id"], url=p["url"], document=document))
        lines = [f"{simfabric.mark(c)}: {c['claim'] or c['id']}" for c in p["checks"]]
        tell("found", said="\n".join([simfabric.found(p), "", *lines[:15], *([f"and {len(lines) - 15} more"] if len(lines) > 15 else [])]), url=p["url"])
    except simfabric.Trouble as ex:
        tell("trouble", said=str(ex))
    except OSError as ex:
        tell("trouble", said=f"SimFabric could not be reached: {getattr(ex, 'reason', ex)}")
    except Exception as ex:                                 # a thread's crash is otherwise seen by nobody
        tell("trouble", said=f"Something went wrong here: {type(ex).__name__}: {ex}")
    finally:
        keep.cleanup()
        busy.release()


class Said(adsk.core.CustomEventHandler):
    @guarded
    def notify(self, args):
        m = json.loads(args.additionalInfo)
        if m["kind"] == "code":
            ui.messageBox(f"Your code is {m['code']}\n\nThe page that opens now must show the same code. Sign in there, and the test starts by itself.", "Sign in to SimFabric")
            webbrowser.open(m["where"])
        elif m["kind"] == "began":
            for d in app.documents:
                design = adsk.fusion.Design.cast(d.products.itemByProductType("DesignProductType"))
                if design and design.rootComponent.entityToken == m["document"]:
                    design.attributes.add(GROUP, "project", m["project"])
            webbrowser.open(m["url"])
        elif m["kind"] == "found":
            if ui.messageBox(m["said"] + "\n\nOpen it on SimFabric?", "SimFabric", adsk.core.MessageBoxButtonTypes.YesNoButtonType) == adsk.core.DialogResults.DialogYes:
                webbrowser.open(m["url"])
        else:
            ui.messageBox(m["said"], "SimFabric")


class Pressed(adsk.core.CommandEventHandler):
    @guarded
    def notify(self, args):
        design = adsk.fusion.Design.cast(app.activeProduct)
        if not design:
            ui.messageBox("Open a design first.", "SimFabric")
            return
        n = len(bodies(design))
        if not n or n > MOST:
            ui.messageBox("No solid body is visible." if not n else f"{n} bodies are visible, and {MOST} can be sent: hide what is not part of it.", "SimFabric")
            return
        had = design.attributes.itemByName(GROUP, "project")
        brief = design.attributes.itemByName(GROUP, "brief")
        text, cancelled = ui.inputBox(f"What is it, and what must it do?\n\nThis sends its {n} visible bodies to your SimFabric account and tests them there.",
                                      "Test in SimFabric", brief.value if brief else "")
        if cancelled:
            return
        if len(text.strip()) < 3:
            ui.messageBox("Say what it is, in a few words.", "SimFabric")
            return
        if not busy.acquire(blocking=False):
            ui.messageBox("SimFabric is still testing the last one.", "SimFabric")
            return
        keep = tempfile.TemporaryDirectory(prefix="simfabric-")
        try:
            design.attributes.add(GROUP, "brief", text.strip())
            files = exported(design, keep.name)
            threading.Thread(target=work, args=(text.strip(), files, had.value if had else None, keep, design.rootComponent.entityToken), daemon=True).start()
        except Exception as ex:
            keep.cleanup()
            busy.release()
            if not isinstance(ex, simfabric.Trouble):
                raise
            ui.messageBox(str(ex), "SimFabric")


class Made(adsk.core.CommandCreatedEventHandler):
    @guarded
    def notify(self, args):
        h = Pressed()
        args.command.execute.add(h)
        handlers.append(h)                                  # Fusion keeps no reference: without ours it is gone


def _clear():
    panel = ui.allToolbarPanels.itemById(PANEL)
    for at in (panel.controls.itemById(COMMAND) if panel else None, ui.commandDefinitions.itemById(COMMAND)):
        if at:
            at.deleteMe()


def run(context):
    global app, ui, said
    app = adsk.core.Application.get()
    ui = app.userInterface
    stop_now.clear()
    _clear()
    app.unregisterCustomEvent(EVENT)
    said = app.registerCustomEvent(EVENT)
    h, m = Said(), Made()
    said.add(h)
    d = ui.commandDefinitions.addButtonDefinition(COMMAND, "Test in SimFabric", "Send this design to SimFabric, have it tested there and see what was found")
    d.commandCreated.add(m)
    handlers.extend([h, m])
    c = ui.allToolbarPanels.itemById(PANEL).controls.addCommand(d)
    c.isPromoted = True


def stop(context):
    stop_now.set()
    _clear()
    app.unregisterCustomEvent(EVENT)
    handlers.clear()
