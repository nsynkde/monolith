# Agent guide: working in Unreal through Monolith

Monolith is the editor-side MCP server agents use to work in an open Unreal editor. This page is for agents and the people who run them at NSYNK.

## Setup

- The server listens on `http://127.0.0.1:<port>/mcp`. The port is set per machine in `<Project>/Saved/Config/WindowsEditor/Monolith.ini` (9316 and 9317 both occur). `mono.py` defaults to 9317; set `MONOLITH_URL` for another port and note the machine's port in the project's `CLAUDE.local.md`.
- The MCP server is reachable from the LAN; see [SECURITY.md](../../SECURITY.md).
- Default for editor work: Monolith plus editor Python. Epic's experimental Unreal MCP (`ModelContextProtocol` plugin) is a fallback only; its port is in the project's `Config/DefaultEditorPerProjectUserSettings.ini` and can differ from the `.mcp.json` entry, so check both.
- Python: run every NSYNK tool with the engine's bundled interpreter, which exists on every machine with the engine and has the same version everywhere (3.11 in UE 5.8, no numpy). The launcher finds it from the project's `.uproject` (engine association → Epic launcher install list → registry for source builds): `Scripts/nsynk/uepy <script> [args]` in Git Bash, `Scripts\nsynk\uepy.cmd <script> [args]` in PowerShell or cmd. It adds `-I -X utf8`; override with `UE_PYTHON`, and set `MONO_PROJECT` outside the project. On Windows `python`/`python3` are often only Store stubs.

## mono.py

Use `Scripts/nsynk/mono.py` instead of raw MCP calls: Monolith responses are large (discover ~8 kB, compiled HLSL ~20 kB, graph dumps 5–30 kB) and every character costs context. Run it without arguments for usage.

- `sig <regex>` — action signatures from `monolith_actions.txt`. Don't call `monolith_discover` or describe for this.
- `call <ns> <action> '<json>' --pick a.b --grep RE` — one call, only the picked part. `PARAMS` may be `@file.json`. Exit code 1 on a Monolith error, so `&&` chains stop early.
- `py <file|code> [args]` — runs editor Python and prints only its output. The first call puts `Scripts/nsynk/` on the editor's `sys.path`, so scripts can `from mono_helpers import *` (`out()` prints one compact JSON line; `save()` saves exactly the named packages and refuses during PIE). For large results, write JSON to a file from Python.
- `compile`, `diag`, `dirty [prefix]`, `save <pkgs>`, `batch steps.json`, `shot`, `capture`, `imgstat` — see the usage text.
- `refresh` rebuilds the signature cache after a Monolith update.
- `mono.py` finds the Unreal project (for screenshots) as the first folder with a `.uproject` above itself or above the current folder; set `MONO_PROJECT` when running it from outside the project.
- Git Bash rewrites a bare `/Game/...` argument into a Windows path; `mono.py` repairs its own arguments. For other tools, set `MSYS_NO_PATHCONV=1`.

## Working rules for agents

- **Before editing any file in the project, check that nobody else has it locked** (Miro Hlava, 16 December 2026): `mono.py py <full path>/Scripts/nsynk/lock_check.py <file, folder or /Game path> ...`. It asks Plastic through the editor's connection and also lists files that aren't at the newest revision. Locked by someone else: don't edit, tell the user who has it. Not at the newest revision: tell the user before editing. This covers everything in the workspace, including levels, configs, plugin sources and docs. If the check can't run (editor closed, source control not connected), say so and ask.
- **Read-only inspection** (Blueprints, levels, assets): hand it to one subagent on a smaller model that uses `mono.py` and returns only the conclusion. Name the exact assets and what to report. Never run Monolith subagents in parallel: the editor serves calls one at a time on its game thread. Writes, checks of one's own edit right after making it, and reads whose exact detail decides the next step stay with the main session.
- **Writes:** one step at a time, verify, then save exactly the touched packages. `compile_blueprint` does not save; unsaved edits are lost if the editor crashes. One structural edit per compile; never batch structural graph edits.
- **Leave nothing marked as unsaved that didn't change** (Miro Hlava, 16 December 2026): recompiling can flag dozens of materials, which hides the real changes and people's own edits. Call `dirty_mark()` before and `only_recompiled_clean(<assets really edited>)` after an edit to a material, material function or Material Parameter Collection (`mono_helpers.py`). Compiled shaders live in the DDC, so those materials never need saving.
- **Open assets:** before editing an asset through Monolith, ask the people working in the editor to close its tab. An open asset editor silently overwrites the edit on its next save. Save right after editing.
- **No saving during Play-in-Editor** (or an MRQ render, which runs as PIE): saves fail silently or crash the editor. Check `is_in_play_in_editor()` in scripts that save.
- **Someone else's editor:** ask before closing or restarting it (needed for C++ builds), unless told to run unsupervised. Never lose unsaved work: check dirty packages first and save only your own.
- **Headless runs** (`UnrealEditor-Cmd <uproject> -ExecutePythonScript=...`) only when the project is not open in an editor.
- **Live edits:** people keep working in the level while an agent works. Re-query actors before acting; don't reuse object paths from earlier in the session.
- **Naming and folders:** follow [Naming, folders and dependencies](naming-and-folders.md). Every name starts with its topic and ends with the detail (`OpacityBase`, `OpacityEmissive`, `Chair_Barcelona_Red`), so related things sort together; new assets only, inside the project folder, no renames or moves unless asked.
- **Dissolve:** 1 = visible and the default everywhere (Blueprints, materials, tools); placed objects must show. Blueprints follow the standard workflow there: Call In Editor `Set<Var>` setters, construction script sets each parameter to itself. Rules in [Dissolve convention](dissolve-convention.md).
- **Material instances:** override only parameters whose value differs from the parent. An override equal to the parent's value stops later changes to the parent from reaching the instance; keep one only when the value is meant to be forced regardless of the parent, and say so. `Scripts/nsynk/mi_overrides.py <MI paths> [clear] [keep=Name,...]` lists and removes equal-valued overrides (Miro Hlava, 2026-12-15).
- **Materials must compile cleanly:** after editing a material or material function, check it has no compile errors before handing it on. A broken shader is recompiled on every MRQ frame (a CBRE sequence went from 5 minutes to 2 hours); see [editor gotchas](editor-python-gotchas.md#lights-capture-rendering).
- **Graph layout:** `auto_layout` is only a starting point; NSYNK graphs follow the design rules in [Make <asset> human readable](make-human-readable.md), which is also the operation for tidying an existing graph.

## Material craft notes

- Generative masks (noise, attractor spheres, distance falloffs) look smoother to the eye after a rough linear-to-perceptual curve before they are applied: `pow(mask, 2)`, or simply `mask * mask` (Miro Hlava, 2026-12-15; CBRE ghost lines). The same idea in reverse: drive a perceptual ramp from a colour's luminance with `pow(luminance, 1/2.2)`.
- Graphs that change material attributes use Get/SetMaterialAttributes, not Break/Make; see [Make <asset> human readable](make-human-readable.md).

More traps: [Editor Python and Monolith gotchas](editor-python-gotchas.md).
