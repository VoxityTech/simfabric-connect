#! python 3
"""SimFabric in Rhino 8: sends each visible solid or mesh as one part, in millimetres, and has SimFabric test it. What it finds
is on the design's page, which opens by itself. Run it from a toolbar button or an alias (README.txt).

It waits only while it sends, with Rhino kept alive; Esc stops it. The test goes on without Rhino."""
import os
import sys
import tempfile
import webbrowser
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import Rhino  # noqa: E402

import simfabric  # noqa: E402

simfabric.CLIENT, simfabric.AGENT = "fabric-addon", "simfabric-rhino"
FOLDER, SECTION, MOST = "from_rhino", "SimFabric", 200


def meshes(shape):
    """The faces of one shape, as Rhino's own mesher sees them; none for a curve, a point or a note."""
    fine = Rhino.Geometry.MeshingParameters.QualityRenderMesh
    if isinstance(shape, Rhino.Geometry.Mesh):
        return [shape]
    if isinstance(shape, Rhino.Geometry.Extrusion):
        shape = shape.ToBrep(True)
    elif isinstance(shape, Rhino.Geometry.SubD):
        shape = shape.ToBrep()
    if isinstance(shape, Rhino.Geometry.Brep):
        return list(Rhino.Geometry.Mesh.CreateFromBrep(shape, fine) or [])
    return []


def triangles(mesh, scale, at=None):
    mesh = mesh.DuplicateMesh()
    if at is not None:
        mesh.Transform(at)
    mesh.Faces.ConvertQuadsToTriangles()
    points = [(p.X * scale, p.Y * scale, p.Z * scale) for p in (mesh.Vertices.Point3dAt(i) for i in range(mesh.Vertices.Count))]
    for i in range(mesh.Faces.Count):
        f = mesh.Faces.GetFace(i)
        yield points[f.A], points[f.B], points[f.C]


def parts(doc):
    which = Rhino.DocObjects.ObjectEnumeratorSettings()
    which.NormalObjects = which.LockedObjects = which.VisibleFilter = True
    which.HiddenObjects = False
    scale = Rhino.RhinoMath.UnitScale(doc.ModelUnitSystem, Rhino.UnitSystem.Millimeters)
    out = []
    for i, obj in enumerate(doc.Objects.GetObjectList(which)):
        if isinstance(obj, Rhino.DocObjects.InstanceObject):       # a block: each thing in it is a part, where the block puts it
            _, pieces, _, places = obj.Explode(True, None, None, None)
            for piece, at in zip(pieces, places):
                out.append((piece.Name or obj.InstanceDefinition.Name, [t for m in meshes(piece.Geometry) for t in triangles(m, scale, at)]))
        else:
            out.append((obj.Name or f"part {i + 1}", [t for m in meshes(obj.Geometry) for t in triangles(m, scale)]))
    out = [(n, simfabric.stl(t)) for n, t in out if t]
    return list(zip(simfabric.named(n for n, _ in out), (d for _, d in out)))


def tell(said):
    Rhino.RhinoApp.SetCommandPrompt(f"SimFabric: {said}")
    Rhino.RhinoApp.Wait()


def box(said):
    Rhino.UI.Dialogs.ShowMessage(said, "SimFabric")


def main():
    doc, pressed = Rhino.RhinoDoc.ActiveDoc, []

    def esc(sender, e):
        pressed.append(True)

    def stopped():
        Rhino.RhinoApp.Wait()
        return bool(pressed)
    Rhino.RhinoApp.EscapeKeyPressed += esc
    try:
        if not simfabric.signed_in():
            def show(where, code):
                webbrowser.open(where)
                tell(f"sign in on the page that opened, if it shows {code}. Esc stops")
            simfabric.sign_in(show, stopped)
        files = parts(doc)
        if not files or len(files) > MOST:
            return box("Nothing visible is a solid or a mesh." if not files else f"{len(files)} parts are visible, and {MOST} can be sent: hide what is not part of it.")
        ok, brief = Rhino.UI.Dialogs.ShowEditBox("SimFabric", f"{len(files)} visible part{'' if len(files) == 1 else 's'} will be sent. What is it, and what must it do?",
                                                 doc.Strings.GetValue(SECTION, "brief") or "", True, None)
        brief = (brief or "").strip()
        if not ok:
            return None
        if len(brief) < 3:
            return box("Say what it is first.")
        doc.Strings.SetString(SECTION, "brief", brief)
        with tempfile.TemporaryDirectory(prefix="simfabric-") as keep:
            for name, data in files:
                (Path(keep) / name).write_bytes(data)
            p = simfabric.have_tested(brief, FOLDER, [(n, Path(keep) / n) for n, _ in files], known=doc.Strings.GetValue(SECTION, "project") or None,
                                      began=lambda p: doc.Strings.SetString(SECTION, "project", p["id"]), tell=tell, stopped=stopped, wait=False)
        webbrowser.open(p["url"])
        Rhino.RhinoApp.WriteLine(f"SimFabric is testing it. What it finds is here: {p['url']}")
    except simfabric.Trouble as ex:
        box(str(ex))
    except OSError as ex:
        box(f"SimFabric could not be reached: {getattr(ex, 'reason', ex)}")
    finally:
        Rhino.RhinoApp.EscapeKeyPressed -= esc
        Rhino.RhinoApp.SetCommandPrompt("Command")
    return None


if __name__ == "__main__":
    main()
