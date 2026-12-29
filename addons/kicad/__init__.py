"""SimFabric in KiCad 8 to 10: a button in the PCB editor (Tools > External Plugins). KiCad 11 uses `plugin.json`."""
import os
import tempfile
import threading

import pcbnew

from . import board


class TestInSimFabric(pcbnew.ActionPlugin):
    def defaults(self):
        self.name = "Test in SimFabric"
        self.category = "Check"
        self.description = "Send this board to SimFabric, run its checks there and see what they found"
        self.show_toolbar_button = True
        self.icon_file_name = os.path.join(os.path.dirname(__file__), "icon.png")

    def Run(self):
        b = pcbnew.GetBoard()
        path = b.GetFileName()
        if not path:
            board.page("Save the board first", "SimFabric names the design after the board's file.")
            return
        folder, name = os.path.dirname(path), os.path.splitext(os.path.basename(path))[0]
        keep = tempfile.TemporaryDirectory(prefix="simfabric-")
        saved = os.path.join(keep.name, "board.kicad_pcb")
        pcbnew.SaveBoard(saved, b, True)                 # a copy, as it is on screen: the person's own file is not touched

        def go():
            try:
                board.run(folder, name, saved)
            finally:
                keep.cleanup()
        threading.Thread(target=go, daemon=True).start()


TestInSimFabric().register()
