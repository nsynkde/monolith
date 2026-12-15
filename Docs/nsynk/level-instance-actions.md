# Level Instance actions (`mesh.level_instance_*`)

The `mesh.level_instance_*` actions are an NSYNK addition, not upstream Monolith. They create and maintain Level Instances and Packed Level Actors without the editor's Save-As dialogs, which block automated work (general agent usage: [Agent guide](agent-guide.md)). They were first used in production to group a large scene into per-area Level Instances.

- **Code:** `Source/MonolithMesh/Private/MonolithMeshLevelInstanceActions.cpp` and its header, registered in `MonolithMeshModule.cpp`; on `nsynk/main`, merged from `nsynk/level-instance-actions`.
- **History:** written at NSYNK in a production project's plugin copy (December 2026), then moved to this repository.
- **Rebuild:** close the project's editor first (its DLL is locked while it runs), then run `Build.bat UnrealEditor Win64 Development -Project=<uproject> -Module=MonolithMesh -WaitMutex -NoHotReloadFromIDE`. The last flag avoids the Live Coding lock that other open editors hold.

## Calling the actions

```
python Plugins/Monolith/Scripts/nsynk/mono.py call mesh <action> '<json>'
python Plugins/Monolith/Scripts/nsynk/mono.py sig level_instance     # current signatures
```

| Action | What it does |
|---|---|
| `level_instance_list(name_filter)` | Lists Level Instances and Packed Level Actors: level, source world, edit state, instance counts. |
| `level_instance_create(level_path*, <actor set>, type=level_instance\|packed, blueprint_path, pivot, pivot_actor, dest_level, label, dry_run)` | Creates a new level, **moves** the actors into it and places the instance. With `type: packed` it also builds the `BPP_` Blueprint (default `<folder>/BPP_<name>`). Pivot options are `center_min_z` (default), `center`, `world_origin` and `actor`. |
| `level_instance_add_actors(name*, <actor set>, commit=true, dry_run)` | Moves actors into an existing instance at their world positions, then commits (and repacks a packed one). |
| `level_instance_edit(name*)` / `level_instance_commit(name, discard)` | Enters or leaves edit mode. Commit saves; `discard: true` throws the edits away. |
| `level_instance_break(name*, levels=1, keep_folders)` | Turns the instance back into loose actors. The level asset stays. |
| `level_instance_repack(name*)` | Rebuilds a Packed Level Actor's Blueprint from its level, for example after the level was edited directly. |
| `level_instance_set_external_actors(name*, external=false)` | Stores the instance level's actors inside the `.umap` (`false`) or as one file per actor under `__ExternalActors__` (`true`). |

**Actor set:** give exactly one of:
- `actor_names` (labels or object names);
- `use_selection: true`;
- `inside_actor` (every actor whose visible geometry lies fully inside that actor's bounds, typically a marker cube).

Then narrow it with:
- `level_filter` (part of a level name);
- `class_filter` (comma-separated exact class names);
- `exclude_names`.

Attached children come along with their parents.

## Rules learned the hard way

- **Always `dry_run` first and read the actor list.** `inside_actor` also catches small unrelated actors, such as spot buttons or ceiling pieces, that happen to sit inside the volume.
- **Object names are not unique across levels.** A name like `StaticMeshActor_19` can exist in several sublevels. Since a later fix, `actor_names` must be unique within `level_filter`; otherwise the call fails and lists every match. Pass `level_filter` with names, or select the actors instead. Before this fix, two marker cubes were packed by mistake.
- **A commit saves more than the instance.** The engine's commit saves the instance level and every level the moved actors came from. Save or discard other open work first, then check in exactly the changed levels.
- **Packed Level Actors pack static meshes only.** Skeletal meshes, Niagara and sequence-bound actors stay outside. Leave sequence-bound actors out entirely, or their sequence bindings break.
- **The editor's own Create Level Instance dialog stores actors as external files** (one `.uasset` per actor under `Content/__ExternalActors__/`). If such a level is checked in without that folder, it is empty for everyone else. Use `level_instance_set_external_actors` with `external: false` to store them inside the `.umap`.
- **Materials get dirty when packing.** The engine sets "used with instanced static meshes" on the materials it needs. Save them with the rest, otherwise packed meshes can render with the default material in packaged builds.
- **Don't run these during Play-in-Editor**, and don't run two Monolith writes at the same time; the editor handles calls one by one.

## Source

Moved on 2026-12-14 from NSYNK's internal project docs, which drew on the record of the tools' first production use on 10 December 2026: the name mix-up they caused, its fix and the external-actors conversion.
