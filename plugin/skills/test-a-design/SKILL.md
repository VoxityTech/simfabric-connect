---
name: test-a-design
description: Test a design someone already has, in simulation, with SimFabric - CAD files (STEP, STL, 3MF, OpenSCAD), a MuJoCo model, a KiCad board or firmware. Use when someone asks whether their own part, board, print or robot will hold, fit, move or work before they build, order or print it. Not for designing something new.
---

# Test a design with SimFabric

The design is theirs. You find out what it must do and measure whether it does. The tools come from the `simfabric` MCP server.

1. Learn what it is and what it must do: loads, materials, sizes, how it is held. Read what their files already say. Ask only for what changes the answer, and say what you assumed.
2. Call `workshop_guide` once, then `start_project` with that description. Give them its address.
3. Bring the files in with `transfer_links`: it returns `curl` lines to run in this computer's shell. Send only what the design needs. Ask before sending a folder that may hold more, and never send secrets. The addresses open the project for an hour, so do not write them into files.
4. Confirm that the parts arrived whole, in the right units and in place, before measuring anything.
5. Register each thing it must do with `check`, computed from their files. Put what cannot be tested here in `cannot_prove`.
6. Call `test_project`, then `project_status` until it is idle.
7. Report what held, what failed and by how much, and what is not proven. Leave their design as it is. Suggest a change, and make it only when they agree.

If the files cannot be sent from here, say so and offer the project's address.
