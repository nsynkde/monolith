# Writes {expression name: behaviour label} for a material: class + the properties that change its result.
# Copies of a parameter (same name) or of a cheap input get the same label. Arg: asset path, out file.
import unreal, json, sys
m = unreal.load_asset(sys.argv[1])
SKIP = {"material_expression_editor_x", "material_expression_editor_y", "material_expression_guid", "desc",
        "expression_guid", "parameter_name", "group", "sort_priority", "b_collapsed", "outer"}
r = {}
for e in (unreal.MaterialEditingLibrary.get_material_function_expressions(m) if isinstance(m, unreal.MaterialFunctionInterface) else unreal.MaterialEditingLibrary.get_material_expressions(m)):
    cls = e.get_class().get_name().replace("MaterialExpression", "")
    lab = [cls]
    try:
        lab.append("param=" + str(e.get_editor_property("parameter_name")))
    except Exception:
        pass
    for p in ("const_a", "const_b", "const_exponent", "const_alpha", "r", "g", "b", "a", "scene_texture_id",
              "default_value", "world_position_shader_offset", "scale", "levels", "noise_function", "quality",
              "turbulence", "output_min", "output_max", "level_scale", "b_tiling", "repeat_size", "r_expr",
              "attribute_get_types", "attribute_set_types", "input_name", "output_name", "input_type"):
        try:
            lab.append("%s=%s" % (p, e.get_editor_property(p)))
        except Exception:
            pass
    r[e.get_name()] = " ".join(lab)
json.dump(r, open(sys.argv[2], "w"), indent=0)
print(len(r), "expressions")
