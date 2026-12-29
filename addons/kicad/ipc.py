"""SimFabric in KiCad 11 and later: KiCad runs this as a program of its own when the button is pressed (`plugin.json`)."""
import tempfile
from pathlib import Path

from kipy import KiCad
from kipy.errors import ApiError, ConnectionError

import board


def main():
    try:
        b = KiCad(timeout_ms=20000).get_board()
        name, folder = Path(b.name).stem, b.document.project.path
        if not name or not folder:
            return board.page("Save the board first", "SimFabric names the design after the board's file.")
        with tempfile.TemporaryDirectory(prefix="simfabric-") as keep:
            saved = Path(keep) / "board.kicad_pcb"
            b.save_as(str(saved), overwrite=True, include_project=False)     # a copy: the person's own file is not touched
            board.run(folder, name, saved)
    except (ApiError, ConnectionError) as ex:
        board.page("KiCad did not answer", f"Close any window that is open in KiCad and press the button again.\n\n{ex}")


main()
