# Operation: make <asset> human readable

"Make `<asset>` human readable" means: clean up the node graph inside a Blueprint, material, material function, Niagara script or other graph asset so it follows NSYNK's graph design rules below, without changing what it does. Named by Miro Hlava on 2026-12-15; first done on the CBRE project's `M_GhostHeroEdge`.

The result must be checked, not assumed: same behaviour as before (fingerprint and compile stats), and a layout check with no avoidable crossings, wires through nodes or overlaps.

## Design rules

Miro's rules (2026-12-10, extended during the CBRE project; this page has been their home since 2026-12-15). Monolith's `auto_layout` is only a starting point.

**All graphs**

- Wires as horizontal as possible. Arrange nodes for that, and use reroute nodes. A wire that has to go around a group of nodes gets one reroute aligned with the group's left edge, a horizontal run, and one reroute aligned with its right edge.
- Ideally no wire crosses another wire or a node. Where the wiring itself forces a crossing (a node fed from both above and below, a switch whose False input comes from the source of its True input), keep it to one and make it short.
- Align to the grid, left edges first, then top edges. One cell is 16 units; a major line every 8 cells (128); zoomed out, 16 cells (256) and 32 cells (512) remain. Prefer 512-, 256-, 128-unit lines, then 64, 32, 16. The output or entry node sits at 0,0. Miro's review of a tidied master material was almost all 1–4 cell nudges onto major lines.
- Straight wires win over top edges on the grid: nodes have different header heights, so equal Y is not straight.

**Blueprints**

- The white exec wires matter most and stay straight and horizontal. Shift each node vertically until its exec pin is on the previous node's exec row.
- Simple getters sit directly above the node they feed, left-aligned, with no gap (the getter's bottom edge touches the node's top). Exceptions, so wires stay straight and uncrossed: getters feeding a pure node (math) go to its left on the pin row like any other input, and so do getters of an exec node whose target (`self`) is wired from another exec node, because a getter above would loop its wire down across that target wire.
- An exec node's output that feeds several later nodes (a cast result used as target by a row of setters) runs as a reroute bus under the row: one reroute right after the source, then per consumer a reroute in the gap to its left (two, one above the other, when a data tree sits in front of the consumer: the wire rises left of the tree and runs above it into the pin).
- Top edges of structural nodes (function entry and return, Branch, Sequence, ForEach, ...) sit on a grid line. A function's entry node is at 0,0.
- Reference: `BP_LevelInstanceController.SetDissolve` (CBRE, laid out by Miro 2026-12-11): the compact SET node one grid cell below the function entry, the following call one cell above the SET, the getter flush above the call.

**Materials**

- Read right to left from the output node at 0,0. The main chain (the spine, a node's first input) runs on the row of the output pin it feeds; side chains get their own rows below it; parameters sit in columns to the left of what they feed. Parameters feeding nodes close to the output stack in the order of the pins they feed, so their wires run parallel.
- Several material outputs: chains are stacked top to bottom in pin order (that is what keeps the wires from crossing). A small chain for a lower pin (World Position Offset, say) stays straight next to the output node, and the bigger chains above it move left, with a long straight wire to the output.
- Pins sit 30 units apart. First pin centre below the node's top edge: 41 on single-line-header nodes (math nodes, Lerp, ComponentMask, Constant, TexCoord, function calls, Custom), 56 on Scalar, Vector and Texture parameters, World Position, Camera Position and other input nodes, 192 for Emissive Color on the output node (every pin shown). A Vector parameter's A output is at 176. Measure real values with the geometry export rather than trusting these.
- Material attributes are read with **GetMaterialAttributes** and written with **SetMaterialAttributes**, listing only the attributes the graph actually reads or changes, never BreakMaterialAttributes/MakeMaterialAttributes with every attribute wired through: the node then shows what the function modifies (Miro Hlava, 2026-12-15). Replacing a Break/Make pair is behaviour-neutral when every Make pin is either passed straight through from the Break or driven by the graph (an unconnected Make pin resets that attribute to its default, which Set would keep instead). Check compile stats of a few instances before and after; see the [gotchas](editor-python-gotchas.md) for building the nodes from Python.
- Each Static Switch gets its own True and False Constant directly to its left, instead of one shared pair wired across the graph.
- A node with many inputs (a Custom node with 20+) can't get all-straight wires: stack its sources in input order, grouped by feature with small gaps, centred on the node.
- Allowed behaviour-neutral restructuring when tidying someone else's material: reroutes, duplicate Constants, duplicate cheap inputs (TexCoord, World Position, a parameter with the same name, which stays one parameter), and swapping the operands of Add and Multiply, and Break/Make Material Attributes → Get/Set Material Attributes (rule above). Nothing else. List every such change for the owner. A duplicated parameter keeps one name for instances, but a new default set in the master has to be set on every copy.
- Named reroutes can't be wired from Python; use plain reroutes or duplicate inputs.

## Tools (materials)

`Scripts/nsynk/graph/` — run `readable.py` from the Unreal project folder with the engine's bundled Python through the launcher: `Plugins/Monolith/Scripts/nsynk/uepy Plugins/Monolith/Scripts/nsynk/graph/readable.py <asset> plan` (Git Bash; `uepy.cmd` in PowerShell). Monolith port as for `mono.py`, see the [agent guide](agent-guide.md). Work files go to `<Project>/Saved/GraphLayout/<asset name>/`. It needs the project plugin **NSYNK_Utilities** (editor function `NSYNKGraphGeometryLibrary.ExportOpenGraphGeometry`, which measures every node and pin from the real Slate widgets).

| Command | What it does | Time (92 nodes) |
|---|---|---|
| `readable.py <asset> plan` | export geometry, behaviour fingerprint, instance list + compile stats, generate a layout, check it, render `before.png` / `planned.png` | 8 s |
| `readable.py <asset> plan --positions my.json` | same, with a hand-edited layout | 8 s |
| `readable.py <asset> apply` | close the material editor, move nodes, save; then `verify` | 8 s |
| `readable.py <asset> verify` | re-export, check, fingerprint vs. plan, compile stats of the master and every MI, render `after.png` | 6.5 s |
| `readable.py <asset> dup jobs.json` | duplicate shared cheap inputs, one copy per listed consumer (`[["Source", "Consumer", "Input"], ...]`), recompile, save | 2–30 s |

Parts, usable on their own:

- `graph_tidy.py` — generates the starting layout from the geometry: tree from the output node, spine on the pin row, side chains packed below (contour packing), left edges on 128-lines (`--snap128 128`; 48 allows 64-lines and a narrower graph), the small-chain-next-to-the-output rule above. Nodes with several consumers are placed at the first; the other wires are listed as "extra consumer", which are the candidates for `dup`.
- `graph_layout.py` — the checker: grid lines per edge, straight wires and small jogs, crossings, wires through nodes, overlaps; `--positions` checks a layout without touching the editor. Wires follow the curve Unreal draws.
- `graph_render.py` — draws the graph as SVG from the geometry (parameter names as titles, 128-grid); `readable.py` turns it into a PNG with headless Edge. Faster and more complete than screenshots of the graph editor.
- `fingerprint.py` + `ue/material_props.py` — behaviour fingerprint: every output expanded into a tree of class + values, reroutes resolved, copies of the same parameter or input treated as one.
- `ue/export_geometry.py`, `ue/apply_positions.py`, `ue/duplicate_inputs.py` — the editor-side steps, run through `mono.py py`.

## Tools (Blueprints)

`Scripts/nsynk/graph/readable_bp.py`, run like `readable.py` (through `uepy`, from the Unreal project folder):

| Command | What it does | Time |
|---|---|---|
| `readable_bp.py <bp> check [graph ...]` | measure, check and render; changes nothing | about 1 s per graph |
| `readable_bp.py <bp> tidy [graph ...]` | remove reroutes, generate the layout, create the reroutes, move every node, then compare behaviour, check, render | 14 s for 7 graphs |
| `readable_bp.py <bp> tidy --dup [graph ...]` | first give every consumer its own copy of each shared pure node | the same, plus the copies |

No graph names means all graphs. It doesn't compile or save: look at `<Project>/Saved/GraphLayout/<blueprint>/<graph>_after.png`, then do both. If it ends with `BEHAVIOUR CHANGED`, don't save; reload the Blueprint from disk. It opens the Blueprint editor and switches tabs while it measures, so warn whoever is working in that editor.

- `bp_tidy.py` is the generator, `bp_edit.py` makes the graph edits, `bp_fingerprint.py` compares behaviour, `ue/bp_geometry.py` is the editor-side measuring. All writes to a graph go through `blueprint.batch_execute`, one call per graph.
- `--dup` (Miro's choice for shared maths): Blueprints evaluate pure nodes per consumer anyway, so copies change nothing. Checked by expanding every exec node's data inputs into expression trees. Result on the light Blueprints: Focus 42 → 97 nodes and 15 → 0 crossings, Base 25 → 29 nodes and 4 → 2 crossings (two loop-index wires).
- Only the first getter goes above an exec node. A second one goes to the left on its pin row, because in a stack the upper getter's wire runs through the lower getter.
- Reroutes are copies of a reroute in another Blueprint, because Monolith can't create one. The default source is CBRE's `BP_CamerasManager`; in another project set `NSYNK_REROUTE_SOURCE="<bp>|<graph>|<node>"`.
- Measuring needs NSYNK_Utilities: `ExportOpenGraphGeometry` with an empty file path focuses a graph tab. That should become its own function.
- Known gap: a function entry that feeds several nodes with more than one input (CBRE `BP_Warehouse.ApplyDissolve`: 6 crossings, 2 overlaps) and two calls fed by the same two kinds of getter (`SetTopLinesFadeDistance`: 2 crossings) still need manual work. Run `check` first and lay out only the graphs that need it.

## Workflow

1. `readable.py <asset> plan`. Look at `planned.png` and the report. If the report lists crossings or wires through nodes that come from shared inputs ("extra consumer"), duplicate those inputs with `dup` (allowed restructuring only), then `plan` again.
2. Fix what the generator can't judge by editing `pos.json` and running `plan --positions`, until the check is clean and the picture reads well. Typical: rows that should line up for meaning, a reroute pair around a group.
3. `readable.py <asset> apply`. It must end with `behaviour UNCHANGED` and `compile stats unchanged`.
4. Report to the owner: before/after pictures, the check numbers, and every restructuring (duplicates, swapped operands, reroutes).
5. Material functions work like materials, with `--stats <MI>,<MI>` naming a few instances that compile the function (a function has no instances of its own); the generator stacks one tree per function output, in output order, the first at 0,0. First done on CBRE's `MF_Ghost` (2026-12-15): 129 → 78 crossings, 103 → 0 overlaps, behaviour and stats unchanged; the rest come from masks that feed several chains.
6. Blueprints: `readable_bp.py`, see [Tools (Blueprints)](#tools-blueprints). First done on CBRE's light Blueprints (`BP_Lights_Controller`, `_Base`, `_Focus`, 15 December 2026).
7. Niagara: the geometry export and the checker work; no generator yet.

## Lessons (2026-12-15)

- Don't close and reopen a material editor more than needed: the first run's close/reopen step hung on an "Out of video memory" dialog on a busy GPU (the editor exits after OK; unsaved work survives only through Restore Packages). `apply_positions.py` closes the editor once and doesn't reopen it or recompile.
- `mono.py` cuts long results: use `--save FILE` for connection graphs. Arguments starting with `--` after `mono.py py <script>` are taken by `mono.py` itself; editor scripts take bare words (`nosave`) and absolute paths (the editor's working folder is not the project).
- The first geometry export after opening an asset often reports 0 nodes (widgets appear a tick later); `readable.py` retries.
- `M_GhostHeroEdge` (CBRE): 81 → 91 expressions (3 World Position, 3 Attractor Falloff and 4 Attractor vector copies, one per attractor block); 16 → 55 of 91 wires straight, 28 → 0 crossings, all left edges on 128-lines; behaviour and instruction counts (298 VS / 346 PS) unchanged.
