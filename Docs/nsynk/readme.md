# NSYNK additions to Monolith

This repository is NSYNK's fork of [Monolith](https://github.com/tumourlove/monolith) (`origin` = `nsynkde/monolith`, `upstream` = `tumourlove/monolith`). Everything about *working with Unreal through Monolith* at NSYNK lives here: the plugin changes, the agent command line, the editor-Python helpers and the knowledge agents need. Project-specific how-to (a project's Blueprints, materials, render recipes) stays in that project's own internal docs.

Decided on 2026-12-14: Unreal projects use a clone of this repository as `Plugins/Monolith`, replacing the plain plugin copy. The tools below then sit at `Plugins/Monolith/Scripts/nsynk/`.

## What NSYNK adds

| Where | What |
|---|---|
| `Scripts/nsynk/mono.py` | Token-lean command line for agents: action signatures from a cache, compact results, editor Python, saving exact packages. [Agent guide](agent-guide.md) |
| `Scripts/nsynk/uepy`, `uepy.cmd` | Runs any of these tools with the project engine's bundled Python (Git Bash / PowerShell). [Agent guide](agent-guide.md) |
| `Scripts/nsynk/mi_overrides.py` | Lists material instance overrides equal to the parent's value and removes them (`clear`). [Agent guide](agent-guide.md) |
| `Scripts/nsynk/mono_helpers.py` | Helpers for editor scripts run through `mono.py py` (`out()`, `save()`, actor/component lookup). |
| `Scripts/nsynk/monolith_actions.txt` | Signature cache for `mono.py sig`; rebuilt by `mono.py refresh` after a Monolith update. |
| `Scripts/nsynk/graph/` | "Make `<asset>` human readable": graph design rules, layout generator, checker, renderer and behaviour check in one command. [Operation](make-human-readable.md) |
| `Source/MonolithMesh/.../MonolithMeshLevelInstanceActions.*` | Dialog-free `mesh.level_instance_*` actions (on `nsynk/main`, from `nsynk/level-instance-actions`). [Level Instance actions](level-instance-actions.md) |
| `Docs/nsynk/naming-and-folders.md` | NSYNK's rules for asset names, folders and dependencies in every Unreal project. [Naming and folders](naming-and-folders.md) |

## Pages

- [Agent guide](agent-guide.md) — setup, `mono.py`, rules for agents working in someone's open editor.
- [Dissolve convention](dissolve-convention.md) — Dissolve 1 = visible and default 1 everywhere; the standard Blueprint workflow (Call In Editor setters, construction script sets each parameter to itself); saved CPD.
- [Editor Python and Monolith gotchas](editor-python-gotchas.md) — traps found in production, with the workaround.
- [Level Instance actions](level-instance-actions.md) — `mesh.level_instance_*` reference and rules.
- [Make <asset> human readable](make-human-readable.md) — the graph design rules and the operation that applies them.
- [Naming, folders and dependencies](naming-and-folders.md) — asset prefixes, folder structure, levels, references and redirectors.

## Branches

- `nsynk/main` — NSYNK's main branch, the one projects clone: upstream plus NSYNK's changes and this folder and `Scripts/nsynk/`. Keep NSYNK files inside `Scripts/nsynk/` and `Docs/nsynk/`, so merging upstream stays conflict-free. File names in `Docs/nsynk/` are lowercase and dash-separated (`agent-guide.md`); upstream's own `Docs/` files keep their upper-case names, which NSYNK doesn't rename.
- `master` — an untouched mirror of upstream `master`; never commit to it. Bring upstream releases into `nsynk/main` with a merge (as for 0.25.0).
- `nsynk/level-instance-actions` — where the Level Instance actions (C++) were written; merged into `nsynk/main` together with upstream 0.25.0 on 2026-12-14. Upstream's own fix for function-input getters (#159) replaced the branch's equivalent fix.

## History

- 2026-12-15: material rules from Miro Hlava: material instances override only what differs from the parent (`mi_overrides.py`); Get/SetMaterialAttributes instead of Break/Make (human-readable rule); perceptual curve on generative masks (agent guide, craft notes).

- 2026-12-15: doc files renamed to lowercase-dash-separated names (`AGENT_GUIDE.md` → `agent-guide.md` etc.; the upper case had been copied from upstream's `Docs/`).

- 2026-12-15: `uepy` launcher (engine Python as the default interpreter); naming, folder and dependency rules added (`naming-and-folders.md`), from Miro Hlava's Show'n'Tell of December 2024 and his decisions of 2026-12-10.

- 2026-12-15: "make <asset> human readable" operation and `Scripts/nsynk/graph/`; the graph design rules moved here from the CBRE project's developer docs.

- 2026-12-14: tools and knowledge moved here from an NSYNK production project, where they lived inside the project's own repository, and from that project's internal docs on the Level Instance tools. `mono.py` now finds the project by looking for a `.uproject` above itself or the current folder (or `MONO_PROJECT`), and puts its own folder on the editor's Python path so `from mono_helpers import *` works without a copy in `Content/Python`.
