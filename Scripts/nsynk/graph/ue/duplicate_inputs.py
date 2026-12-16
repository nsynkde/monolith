# Runs inside Unreal via mono.py py. Args: asset_path jobs.json [nosave]
# jobs.json: [["SourceExpression", "ConsumerExpression", "ConsumerInput"], ...] (names with or without the
# "MaterialExpression" prefix; input "" for single-input nodes). For each job, duplicates the source (same class
# and properties, so a parameter keeps its name and stays one parameter) and wires the copy's first output into
# that consumer input instead of the shared source. Only for cheap inputs (parameters, TexCoord, World Position,
# Constants; in functions also a pure node such as Saturate of a parameter, then dup the parameter too), see Docs/nsynk/make-human-readable.md. Recompiles; saves unless "nosave".
import json, sys, unreal
from mono_helpers import dirty_mark, only_recompiled_clean  # mono.py puts Scripts/nsynk on sys.path
asset, jobfile = sys.argv[1], sys.argv[2]
m = unreal.load_asset(asset)
unreal.get_editor_subsystem(unreal.AssetEditorSubsystem).close_all_editors_for_asset(m)
L = unreal.MaterialEditingLibrary
ex = {}
fn = isinstance(m, unreal.MaterialFunctionInterface)
for e in (L.get_material_function_expressions(m) if fn else L.get_material_expressions(m)):
    ex[e.get_name()] = e
    ex[e.get_name().replace("MaterialExpression", "")] = e
made = []
for src, dst, inp in json.load(open(jobfile, encoding="utf-8")):
    c = L.duplicate_material_expression(None, m, ex[src]) if fn else L.duplicate_material_expression(m, None, ex[src])
    made.append([src, c.get_name().replace("MaterialExpression", ""), dst, L.connect_material_expressions(c, "", ex[dst], inp)])
dirty_mark()
L.update_material_function(m) if fn else L.recompile_material(m)
only_recompiled_clean(asset)
saved = False
if "nosave" not in sys.argv[3:] and not unreal.EditorLevelLibrary.get_pie_worlds(False):
    saved = unreal.EditorAssetLibrary.save_loaded_asset(m, False)
print(json.dumps({"made": made, "saved": saved}))
