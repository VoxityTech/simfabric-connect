"""FreeCAD runs this when its window opens. Only the button is made here; the rest is read when it is first pressed."""
from pathlib import Path

import FreeCADGui as Gui


class Show:
    def GetResources(self):
        from freecad import SimFabric
        return {"MenuText": "Test in SimFabric", "ToolTip": "Have SimFabric test what is visible, before you build it",
                "Pixmap": str(Path(SimFabric.__file__).parent / "resources" / "SimFabric.png")}

    def IsActive(self):
        return True

    def Activated(self):
        from freecad.SimFabric import panel
        panel.show()


class Everywhere:
    """A toolbar of its own in every workbench: the first line makes it, the second puts the button in it."""

    def modifyToolBars(self):
        return [{"append": "SimFabric", "toolBar": ""}, {"append": "SimFabric_Show", "toolBar": "SimFabric"}]


Gui.addCommand("SimFabric_Show", Show())
Gui.addWorkbenchManipulator(Everywhere())
