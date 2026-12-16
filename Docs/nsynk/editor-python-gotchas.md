# Editor Python and Monolith gotchas

Traps found in NSYNK production work (UE 5.8, December 2026), each with what to do instead. Add new ones here, dated.

## Levels and assets

- `EditorLoadingAndSavingUtils.save_map(world, new_path)` writes a copy, but the editor keeps editing the original world: later edits land in the source level. Load the new level before editing. Level copies also break Level Sequence camera bindings (they resolve to 0 objects): duplicate the sequence, `add_possessable` and `set_camera_binding_id` again.
- Never `EditorAssetLibrary.duplicate_asset` a map and then `load_level` the copy: it crashed the editor with a fatal "World Memory Leaks" (2026-12-10). Copy a level with `save_map` (see above) or build it from `new_blank_map`.
- `get_editor_property("custom_primitive_data")` returns the saved default CPD, not the live value. CPD written with `set_custom_primitive_data_float` in the editor is not saved; use `set_default_custom_primitive_data_float` for a saved default. Check live values by rendering.
- CPD on components of construction-script Blueprints is reset whenever the construction script reruns (PIE, MRQ, level streaming). Set it at runtime from a controller.

## Blueprints

- Blueprint functions are not Python methods: `actor.call_method("SetDissolve", (v,))`. Blueprint variables: `set_editor_property("Dissolve", v)`. C++ `BlueprintSetter` functions are not exposed to Python.
- In editor worlds, `AActor::ProcessEvent` runs only Call In Editor functions unless the caller is inside `FEditorScriptExecutionGuard`. A C++ event meant to run Blueprint code in the editor must open that guard.
- In editor worlds, `UWorld::AddToWorld` reruns the construction scripts of a streamed level's actors after `ALevelInstance::OnLevelInstanceLoaded`, resetting what was set there. Hook `FWorldDelegates::LevelAddedToWorld` instead.
- `set_editor_property` on Packed Level Actor components reruns the construction script and drops instance edits. Use setter functions (`set_render_in_main_pass`, ...). On a freshly spawned Packed Level Actor, setters only take effect from a later Python call.

## Materials

- `material.build_material_graph`: MaterialFunctionCall pins don't exist yet while wiring; connect them afterwards. CollectionParameter nodes get ParameterId 0 and read the default: set the parameter name to another value and back.
- **Three editor crashes on 2026-12-15 (CBRE, UE 5.8), all an access violation inside the Python plugin at the same address.** The third came during an ordinary editor tick (Engine → CoreUObject → PythonScriptPlugin), seconds after a save, about four minutes after a script failed with a traceback while holding Python wrappers of material expressions it had just deleted (`delete_all_material_expressions`, then a list over `unreal.ObjectIterator(unreal.MaterialExpression)`). Likely cause: the failed run's traceback keeps those wrappers alive, the garbage collector frees the expressions, and Python later touches freed memory. The first two crashes surfaced in `material.recompile_material` right after building a material from Python, probably the same pattern. Rules: don't iterate `unreal.ObjectIterator` over material expressions (count with `MaterialEditingLibrary.get_num_material_expressions`, read the graph with Monolith `material.export_material_graph`); keep expression references inside a function so they die with it; if a script that deleted UObjects fails, restart the editor before more work, or at least run `sys.last_traceback = sys.last_value = None` and `unreal.SystemLibrary.collect_garbage()` while nothing important is unsaved; recompile from editor Python (`MaterialEditingLibrary.recompile_material`) rather than Monolith `material.recompile_material`, and read errors with `material.get_compilation_stats`. `delete_all_material_expressions` removes only part of a big graph per call: loop until `get_num_material_expressions` is 0. `unreal.MaterialExpressionTanHalfFieldOfView` is not exposed to Python: use a Custom node with `View.ViewToClip[0][0]`.
- Named reroutes can't be wired from Python (the declaration is protected); use plain reroutes.
- `GetMaterialAttributes` / `SetMaterialAttributes`: setting `attribute_get_types` / `attribute_set_types` from Python (or Monolith `set_expression_property`) does not add the pins; the node rebuilds them only in the open graph editor. Set the pin arrays too, with Monolith `set_expression_property`: `Outputs` = `((OutputName="MaterialAttributes"),(OutputName="BaseColor"),...)` on Get, `Inputs` = `((InputName="MaterialAttributes"),(InputName="BaseColor"),...)` on Set (this clears the Set node's wires; reconnect them), then wire by those names. Never save a Get node whose output count isn't attribute count + 1: loading it trips an engine assert. Attribute GUIDs: `FMaterialAttributeDefinitionMap::InitializeAttributeMap` in the engine source (2026-12-15).

## Lights, capture, rendering

- `set_attenuation_radius()` on a point light silently does nothing from Python; set the `attenuation_radius` property.
- `HighResShot` stalls while the editor window is in the background; preview through MRQ instead.
- `SceneCapture2D` ignored post-process materials in one production project; check post-process looks through MRQ.
- **An MRQ render that takes far too long can be a material that doesn't compile.** A shader with a compile error is recompiled on every rendered frame instead of once. On CBRE (2026-12-15) Alex found `MF_GhostLook` with a compile error while rendering sequences; fixing the function cut the render from about 2 hours to 5 minutes. Before tuning MRQ settings, check the Output Log / Message Log for shader compile errors or ask Monolith for the materials in the shot (`material.get_compilation_stats` lists errors; avoid `material.recompile_material`, see Materials). After editing a material or function, confirm it compiles without errors before anyone renders with it.

## Tool quirks

- `mono.py` defaults to port 9317; many machines run 9316 (see the [agent guide](agent-guide.md)).
- `mono.py` cuts long results (about 1500 characters): use `--save FILE`. After `mono.py py <script>`, arguments starting with `--` are taken by `mono.py`; editor scripts should take bare words and absolute paths (2026-12-15).
- A blocked editor (every call times out) may be showing a modal dialog: list the editor's window titles (Win32 `EnumWindows` for the UnrealEditor process) and read an "Error" dialog's Edit control with `WM_GETTEXT`. On 2026-12-15 it was "Out of video memory … Exiting…": OK quits the editor, so ask the people working in it first.
- Git Bash mangles `/Game/...` arguments for tools other than `mono.py`; use `MSYS_NO_PATHCONV=1`.

More Niagara, material, Sequencer and texture traps exist in team members' local agent notes; move them here when convenient.
- **`blueprint.copy_nodes` into a graph that already has a node of that name swaps the names** (found 16 December 2026). The engine's importer gives the copy the name from the text and renames the EXISTING node. Node names are the IDs Monolith uses, so after copying `K2Node_X_0` within its own graph, `K2Node_X_0` is the new, unlinked copy and the original with all its links has a new name. That explains the earlier "copies keep all links" and "`new_node_ids` is stale" reports. Fixed in the fork's source: the originals get their names back after the import, and copies get their own GUID and no links to nodes outside the copied set. Built and tested on 16 December 2026 (eight cases: single, repeated, linked and exec nodes in the same graph, reroutes from another Blueprint; `new_node_ids` is right too). On an older build, diff the node list before and after, and don't reuse an ID from before the copy. For a fresh math or getter node use `add_node`. To copy reroutes, make them all before wiring any: unlinked ones are interchangeable. Copies also share the source's **pin IDs**, so key pins by node + pin ID (`graph_layout.py` does).
- **`blueprint.set_function_params` adds, it doesn't replace:** calling it twice gives the function a second, unused set of inputs (`Value1`). Remove them with `blueprint.remove_function_param` (found on `BP_Warehouse`, 16 December 2026).
- **Testing a Blueprint actor's function from Python needs an actor in a world.** On an object made with `unreal.new_object` the call returns without running anything. Use `EditorActorSubsystem.spawn_actor_from_class(cls, location, rotation, True)` (transient) and destroy it afterwards.
- **Reroute wiring through Monolith:** connecting a fresh reroute's output to another reroute's input sometimes comes out reversed (the target's existing input link is replaced). Not explained yet; after wiring reroutes, compare the links with the plan and repair (CBRE `bp_apply.py` does).
- **`blueprint.disconnect_pins` with `target_node`/`target_pin`** breaks only that link (verified 15 December 2026).
