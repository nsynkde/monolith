# Naming, folders and dependencies

How NSYNK names Unreal assets, structures folders and keeps references clean. Applies to every NSYNK Unreal project and every agent creating content through Monolith or editor Python. Based on Miro Hlava's Show'n'Tell (December 2024) and his decisions of 2026-12-10 and 2026-12-15; see [Source](#source).

The test behind every rule: what happens if this asset is migrated, with all its dependencies, to another project? The structure should also let a tired colleague find the right asset in a five-minute break between rehearsals.

## Before you create anything

- **New assets only.** The rules apply to assets and folders you create. Existing assets keep their names and places: no renames or moves unless asked (Miro, 2026-12-10). Renames leave redirectors and touch other people's files.
- Find the project folder first (the project's own docs or `CLAUDE.md` name it); ask if it is unclear. Project docs may list local exceptions, such as an existing level name that stays.
- Look at the names already used in the target cluster and match them.

## Word order: topic first

Applies to everything you name: assets, variables, material and Niagara parameters, functions' inputs, parameter groups, actor labels, folders (Miro, 2026-12-16).

**Put the topic first and the detail last**, roughly the opposite of normal English. Unreal lists most names alphabetically, so things that belong together then sit together.

| Instead of | Use |
|---|---|
| `RedBarcelonaChair` | `Chair_Barcelona_Red` |
| `BaseOpacity`, `EmissiveOpacity` | `OpacityBase`, `OpacityEmissive` |
| `MinNoise`, `MaxNoise`, `NoiseScale` | `NoiseMin`, `NoiseMax`, `NoiseScale` |

- **Think of the list the user will see** (Details panel, Content Browser, Outliner, My Blueprint, Sequencer track menu): in which order and grouping does each name appear, and are related things next to each other? Choose the first word by what someone would look for.
- Look at the names already there and join an existing topic word instead of adding a synonym (`Opacity…` and `Alpha…` for the same thing end up apart).
- Parameter groups and sort priorities help too, but don't replace this: names also show up in places that ignore them, such as search results and code.
- The rule is for new names. Renaming an existing parameter or variable drops the values set on instances and breaks Blueprint, Sequencer and script references that use the name, so only do it when asked.

## Asset names

- Pattern: `[Prefix_][Asset_][Specification_]Name[_Suffix]`, general → specific, so names sort themselves: `SM_Chair_Barcelona_Black_Backrest`, `SM_Chair_Barcelona_White`, `SM_Chair_Eames`, not `SM_Black_Barcelona_Chair`.
- Casing: PascalCase, Pascal_Snake_Case or a mix. Not UPPERCASE, SCREAMING_SNAKE_CASE, camelCase or kebab-case.
- No dates, versions, `_new`, `_final`, `_old`, `_v2`, `Copy`, `1`/`2` duplicates, `asdf`-style placeholders or typos. Version control holds the history.
- Be specific: a chair-only material is `MI_Chair_Barcelona_White`, not `MI_White`.

## Prefixes and suffixes

Every asset is a `.uasset`, so the prefix is the only way to see its type outside the editor. Reference: the [Unreal Directive asset-naming table](https://unrealdirective.com/resources/project-standards/asset-naming/) (Miro, 2026-12-10). Common ones:

| Type | Name |
|---|---|
| Static mesh, skeletal mesh | `SM_`, `SK_` |
| Blueprint, interface, function library | `BP_`, `BPI_`, `BPFL_` |
| Widget Blueprint, Editor Utility Widget | `WBP_`, `EUW_` |
| Enum, struct | `EEnumName`, `FStructName` (no underscore: the C++ convention most of the Unreal community uses) |
| Data Asset, Data Table | `DA_`, `DT_` |
| Material, instance, function, parameter collection | `M_`, `MI_`, `MF_`, `MPC_` |
| Post-process, decal, UI material | `M_Name_PP`, `M_Name_Decal`, `M_Name_UI` |
| Niagara system, emitter | `NS_`, `NE_` |
| Level Sequence, PCG graph | `LS_`, `PCG_` |
| Render target, media texture | `RT_`, `MT_` |
| Texture | `T_Name_Suffix`, suffix by content: `_BC` base colour, `_D` diffuse, `_N` normal, `_R` roughness, `_M` metallic, `_O` (ambient) occlusion, `_ORM` packed occlusion/roughness/metallic, `_E` emissive, `_H` height, `_A` opacity |

- `_BC` and `_D` are not the same: base colour is the PBR albedo (no lighting, no shadows), diffuse is an older non-PBR colour map that may contain shading. Name the map by what it is.
- Packed textures are `_ORM` by default (occlusion in R, roughness in G, metallic in B), matching `_O` for a single occlusion map. Another packing gets the channel letters in its own order.
- Not used: `MM_`, `S_` (meshes or structs), `E_`, `F_` (enums and structs: no underscore), `W_` (widgets), `PP_`, `_AO`, `_Inst`, `_TMP`.
- **Levels have no prefix and no suffix** (no `L_`, no `_P`): they are `.umap` files and already recognizable outside Unreal. They live in a `Maps` folder in the project folder.
- Anything not in the table above: look it up in the Unreal Directive table rather than inventing a prefix.

## Folders

**One project folder.** Treat the project like a plugin: everything NSYNK creates goes into one folder under `Content`, named `Client_Project` (Pascal_Snake_Case, for example `Client_ProjectName`). Work only there.

- **No generic top-level folders.** `Content/Materials`, `Content/Textures`, `Content/Blueprints`, `Content/Maps`, `Content/Shared` and the like clash when content moves between projects. NSYNK work never creates them or adds to them.
- **Other packages are read-only.** Marketplace packs, Megascans, engine content, and client or other vendors' folders (including generic top-level folders a client project already has) may be referenced, but never edited or added to. To change such an asset, duplicate it into the project folder and change the copy.
- **The NSYNK toolkit** (folder `Nsynk_DesignTools`, from the UE_DesignTools repository) is not and won't become a plugin. It is added to a project once, as its own top-level folder, and may then be changed in that project as needed. Changes don't flow back: ideas worth keeping are recreated in the DesignTools repository. Project assets still don't go into the toolkit folder.

**Three folder types, ranked:** project folder → content clusters (a subject: `Furniture`, `Chair`, `Environment_LivingRoom`) → organizational folders (by asset type). A higher-ranked folder never sits inside a lower-ranked one.

- Right: `Furniture/Chair/Materials/`. Wrong: `Furniture/Materials/Chair/`.
- Organizational folders may sit *beside* clusters for assets that are genuinely shared: `Furniture/Materials/M_Furniture_Master`.
- Standard organizational names, plural, existing words rather than invented ones: `Blueprints` (not `BPS`), `Geometries`, `Materials`, `Textures`, `Functions`, `FX`, `PCG`. At project level: `Maps`, `Sequences`.
- **Key asset in the cluster root.** The asset others should use (for example `BP_Chair`) sits directly in the cluster folder; supporting assets go in its subfolders. Nobody should have to guess between `Blueprints/BP_Chair` and `Geometries/SM_Chair`.
- **As deep as possible.** If you are unsure whether an asset will be reused, it won't be: keep it inside its cluster. Prefer several simple, similar assets over one asset that does everything (easier to change at the last minute).
- Not too flat, not too deep.
- Know Unreal's special folders and leave them alone: `__ExternalActors__`, `__ExternalObjects__`, `Collections`, `Developers/<Name>`, `Movies`.

## Dependencies

Every reference between assets is a dependency that travels on migration and in builds.

- **Fine:** within one folder; down into a cluster's own subfolders; up to a genuinely shared parent (`BP_Furniture_Base` used by `BP_Chair`) — but only if it is really reused, otherwise move it down; anything that stays inside one content cluster.
- **Bad:** from one cluster into another (the coffee machine using the chair's chrome material). Whoever changes the chair breaks the coffee machine without knowing. Move the shared asset up into a shared folder beside the clusters instead.
- **With care:** references into another package (a Megascans material), only while that package stays read-only.
- **Very bad:** loops of two or more assets referencing each other. Unreal then reports the whole project as related on migration and packs everything into builds.
- No plugin or pack duplicates dropped into random folders.

**Across branches and repositories.** In bigger projects an asset keeps the name and place it first gets: renaming or restructuring later has to be carried across every branch (and every repository that shares the content), takes a lot of time and breaks things. So get the name and folder right when you create an asset. Restructure only when it is really needed, at a moment agreed with the team, with the branches merged first and one person doing it.

## Where an edit is saved

**Materials go on the mesh asset** by default. A material set on an actor in a level is only for a deliberate one-off override. Reason: artists tend to drag a material onto a mesh in the level they work on, which looks right there, but a mesh meant for reuse (a chair that looks the same in every level) has to ship with its materials. Otherwise its actors must be copied from level to level, and wrapping the meshes into a Blueprint means re-applying every material.

Unreal overrides properties at several levels (mesh asset, Blueprint, level actor, sequence), so it is not always obvious which package an edit lands in: a material set on the static mesh asset changes the `.uasset`; set on the actor, it changes the level (or its external actor file). Know which package you change before editing and save exactly that package. Editing a level or asset someone else has open causes file conflicts.

## Moving, renaming and redirectors

- Move or rename only when asked. Moving a referenced asset leaves a redirector at the old path, so referencing files (often someone else's level) don't need saving right away.
- Keep "Show Redirectors" on in the Content Browser.
- Fix redirectors that only your own assets reference right away (Content Browser: right-click the folder → "Update Redirector References"). For ones that touch other people's files, ask and agree on a time, ideally a regular team slot where one person fixes all redirectors in the project folder.
- Moving from editor Python (worked on 2026-12-15, 8 materials plus a level redirector): `AssetToolsHelpers.get_asset_tools().rename_assets([AssetRenameData(asset, new_folder, name), ...])` moves the assets and leaves redirectors. Python has no "fix up redirectors" call; instead save every package the asset registry lists as a referencer of a redirector (`EditorLoadingAndSavingUtils.save_packages(pkgs, False)` writes the new paths), check that `get_referencers` of each redirector is empty, then `EditorAssetLibrary.delete_asset(redirector)` and `delete_directory` for the emptied folder. Check dirty packages first: saving a level someone has unsaved edits in would publish them.
- Scripted renames and deletes through other tools are unreliable: a rename through a script tool leaves a redirector, and deleting that redirector from a script can report success while the file stays on disk and keeps blocking later renames (seen 2026-11 with Epic's Unreal MCP). To replace an asset under the same name, point the users at a temporary copy, delete the old asset, create the new one under the final name, repoint, then delete the temporary copy. Never rename to get there.

## Files outside Unreal

Renders, screenshots and exports that leave version control (Google Drive, e-mail) do carry date and version, because they travel without their folder: `YYMMDD_[Client_][Project_][Category_]Name[_Version]`, for example `241122_FavouriteClient_PresentationName.pdf`. Inside the Unreal project, never.

## Changed since the 2024 Show'n'Tell

The 2024 slides left several points open or used older choices; these are the current rules:

- Levels: the slides said "no prefix, some use `P_`, TBD"; Unreal Directive uses `L_`. Now: no prefix and no suffix (Miro, 2026-12-10).
- Structs `F` or `S`: `FStructName`; enums `EEnumName`; no underscore in either (Miro, 2026-12-15).
- Base colour `_D` or `_BC`: both, for different maps: `_BC` base colour, `_D` diffuse (2026-12-15). Occlusion `_O`; packed `_ORM` by default (the slides' example used `_ARM`).
- Widgets `W_` or `WBP_`: `WBP_` (2026-12-15; the 2026-12-10 notes had said `W_`).
- Generic top-level folders: "avoid" became forbidden for NSYNK work (2026-12-10); client folders that already exist are read-only packages.
- The NSYNK toolkit: copied into a project once and changed there freely, not a plugin, no changes back to the repository (2026-12-15).
- Materials on the mesh asset unless a deliberate one-off override; names and folders right at creation because restructuring across branches and repositories is expensive (2026-12-15).
- Reference: the Unreal Directive table replaced both the older internal guide on docs.nsynk.de (which used `S_`, `WBP_`, `PP_`) and Allar's ue5-style-guide; the table's URL has moved since 2024. Where NSYNK differs from the table (enums, structs, widgets, `_D`/`_BC`, `_O`), this page wins.

Still open:

- Some projects still have an older `NSYNK/...` toolkit folder that also collected project assets; renaming it needs the whole team.

## Source

- Miro Hlava, Show'n'Tell "Naming convention, folder structures and dependencies", November/December 2024 (21 slides; NSYNK Shared wiki: `sources/2024-12-show-and-tell-naming-convention`, synthesis `concepts/asset-naming-and-folder-structure`).
- Miro Hlava's decisions of 2026-12-10 (Shared wiki: `sources/2026-12-10-miro-naming-and-folder-decisions`): Unreal Directive as the reference, unprefixed levels, new assets only, no clash-prone top-level folders.
- Miro Hlava's decision of 2026-12-16 (in a Claude Code session): topic-first word order for assets, variables and material parameters.
- Miro Hlava's decisions of 2026-12-15 (in a Claude Code session): `FStructName`, `EEnumName`, `_BC` vs `_D`, `_O` and `_ORM`, `WBP_`, the toolkit workflow, materials on the mesh asset, names and folders right at creation.

## History

- 2026-12-16: word order rule (topic first) for all names, not only assets.
- 2026-12-15: page created from the Show'n'Tell, the 2026-12-10 decisions and the naming rules used on the CBRE project; the open points settled by Miro the same day.
