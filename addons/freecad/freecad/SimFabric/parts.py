"""What is visible in a FreeCAD document, one part each, where it stands. FreeCAD's lengths are millimetres."""
import FreeCAD as App
import Part

from .simfabric import named, stl


def leaves(doc):
    """(the outermost object, the way in from it, the object there), groups, assemblies and links opened, hidden ones left out."""
    def inside(root, path, obj, deep):
        below = obj.getSubObjects() if deep < 30 else ()
        if not below:
            yield root, path, obj
            return
        for sub in below:
            shown = obj.isElementVisible(sub.rstrip("."))          # 1 or 0; -1: it has no say, so the object's own switch counts
            child = root.getSubObject(path + sub, retType=1)
            if child is None or shown == 0 or (shown == -1 and not child.Visibility):
                continue
            yield from inside(root, path + sub, child, deep + 1)
    for root in doc.Objects:       # not `RootObjects`: that leaves out a visible part which a link, a mirror or a drawing refers to
        held = root.getParentGeoFeatureGroup() or root.getParentGroup() or root.isDerivedFrom("App::LinkElement")
        if root.Visibility and not held:
            yield from inside(root, "", root, 0)


def triangles(shape):
    points, faces = shape.tessellate(min(0.1, max(0.005, shape.BoundBox.DiagonalLength / 2000)))
    return [tuple((points[i].x, points[i].y, points[i].z) for i in f) for f in faces]


def collect(doc):
    """What to send, as (file name, what is in it), and the names of what is visible but has no body to test."""
    solid, meshes, flat = [], [], []
    for root, path, obj in leaves(doc):
        if obj.isDerivedFrom("Mesh::Feature"):
            at = root.getSubObject(path, retType=4) if path else obj.Placement.toMatrix()
            meshes.append((obj.Label, [tuple(tuple(at.multVec(App.Vector(*p))) for p in f.Points) for f in obj.Mesh.Facets]))
            continue
        shape = Part.getShape(root, path)
        if not shape.isNull() and shape.Solids:
            solid.append((obj.Label, shape))
        elif not shape.isNull() and shape.Faces and not obj.isDerivedFrom("Part::Datum") and not obj.isDerivedFrom("App::DatumElement"):
            flat.append(obj.Label)
    data = [(label, stl(triangles(s))) for label, s in solid] + [(label, stl(t)) for label, t in meshes]
    data = [(label, d) for label, d in data if d]
    out = list(zip(named(label for label, _ in data), (d for _, d in data)))
    if solid:
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory(prefix="simfabric-") as keep:
            Part.makeCompound([s for _, s in solid]).exportStep(str(Path(keep) / "design.step"))
            out.append(("design.step", (Path(keep) / "design.step").read_bytes()))
    return out, flat
