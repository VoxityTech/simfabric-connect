# SimFabric, where you already work

[SimFabric](https://simfabric.tech) designs machines and tests them in simulation. This repository holds what connects it to other programs.

**It is opening soon, one program after another.** [simfabric.tech/connect](https://simfabric.tech/connect) shows which are open.

| Folder | What it is |
|---|---|
| `plugin/` | The plugin for assistants: the server's address and three skills (get started, design a machine, test a design) |
| `cli/` | The command line, one Python file with nothing to install, and a helper for notebooks |
| `addons/` | A "Test in SimFabric" button for Blender, KiCad, Fusion, FreeCAD, OrcaSlicer, Rhino and SOLIDWORKS |
| `examples/` | Settings to copy into editors, and a GitHub workflow |
| `github/` | The GitHub action |

## Claude Code

```
/plugin marketplace add Nithish-Sri-Ram/simfabric-connect
/plugin install simfabric@simfabric
```

## What it can reach

You sign in on SimFabric and allow each program once. It can start designs, work on them and read them. It cannot see your payments or keys, change
your account or delete a design. You can end it in SimFabric's Settings. See the [Privacy policy](https://simfabric.tech/legal/privacy).

Every result is a simulation. It does not certify that a machine is safe.

## Licence

Apache-2.0, in `LICENSE`. The Blender add-on in `addons/blender` is GPL-3.0-or-later. The licences cover this code, not SimFabric's name, its logo or
the service itself. Problems and questions: [simfabric.tech/support](https://simfabric.tech/support).
