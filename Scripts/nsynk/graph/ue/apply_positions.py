# Runs inside Unreal via mono.py py. Args: asset_path positions.json [nosave]
# Moves material expressions to the positions (keys: expression names with or without "MaterialExpression").
# The output node ("Root") can't be moved from Python and is skipped. Closes the asset's material editor first
# (it edits a copy that would overwrite this on its next save) and does not reopen it. No recompile: positions
# don't change the shader. Saves unless "nosave" is passed or Play-in-Editor runs.
import json, sys, unreal
asset, posfile = sys.argv[1], sys.argv[2]
m = unreal.load_asset(asset)
unreal.get_editor_subsystem(unreal.AssetEditorSubsystem).close_all_editors_for_asset(m)
ex = {e.get_name(): e for e in (unreal.MaterialEditingLibrary.get_material_function_expressions(m) if isinstance(m, unreal.MaterialFunctionInterface) else unreal.MaterialEditingLibrary.get_material_expressions(m))}
pos = json.load(open(posfile, encoding="utf-8"))
moved, unknown = 0, []
for k, (x, y) in pos.items():
    if k == "Root":
        continue
    e = ex.get(k) or ex.get("MaterialExpression" + k)
    if e is None:
        unknown.append(k)
        continue
    x, y = int(round(x)), int(round(y))
    if (e.material_expression_editor_x, e.material_expression_editor_y) != (x, y):
        e.set_editor_property("material_expression_editor_x", x)
        e.set_editor_property("material_expression_editor_y", y)
        moved += 1
saved = False
if moved:
    m.modify()
    if "nosave" not in sys.argv[3:] and not unreal.EditorLevelLibrary.get_pie_worlds(False):
        saved = unreal.EditorAssetLibrary.save_loaded_asset(m, False)
print(json.dumps({"moved": moved, "unknown": unknown, "saved": saved}))
