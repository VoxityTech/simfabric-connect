---
name: design-a-machine
description: Design a physical machine from a description (robot, drone, vehicle, mechanism, tool, gadget, enclosure, circuit with firmware) and prove it in simulation with SimFabric. Use when someone wants a new machine or part designed, or wants a SimFabric design changed. Not for a design they already have as files.
---

# Design a machine with SimFabric

You are the designer. SimFabric is the workshop and the independent test. Its tools come from the `simfabric` MCP server.

1. Call `workshop_guide` once, before the first project. It is the current word on the tools and on what counts as a test.
2. Call `start_project` with what the person asked for, every size, limit and condition included. Give them its address at once, so they can watch. To change a design they have there, find it with `list_projects` instead.
3. Work with `run`, `write_file` and the rest. When a step answers that it is still running, call `wait_for_step`. Use `job_start` for hours of work.
4. Register each claim that matters with `check`, computed from the design's own files. Put what cannot be tested here in `cannot_prove`.
5. Call `test_project`, then `project_status` until it is idle. Change the design, not the test, when something fails, and test again.
6. Finish with `show_project` and an honest account: what held, what failed, what is weak and what is not proven. It has been simulated, never built.

If no place is free, `list_projects` shows what is being worked on, and `stop_project` gives a place back. Ask the person first.
