# Material instances: lists parameter overrides whose value equals the parent's, and removes them with "clear".
# Runs inside Unreal via mono.py py. NSYNK rule (Miro Hlava, 2026-12-15): an MI overrides only what differs from its parent,
# so changes to the parent keep propagating; an equal-valued override is kept only when it is meant as a hard force.
#   mono.py py D:/.../mi_overrides.py /Game/Path/MI_A /Game/Path/MI_B [clear] [keep=Param Name,Other Name]
# Scalars and vectors only (static switches and textures are reported, not touched). Saving is left to the caller.
import sys
import unreal

MEL = unreal.MaterialEditingLibrary
TOL = 1e-4
args = [a for a in sys.argv[1:]]
clear = "clear" in args
keep = set()
for a in args:
    if a.startswith("keep="):
        keep = {k.strip() for k in a[5:].split(",") if k.strip()}
paths = [a for a in args if a.startswith("/")]


def parent_names(parent):
    """Parameter names the parent exposes, by type."""
    return (set(str(n) for n in MEL.get_scalar_parameter_names(parent)), set(str(n) for n in MEL.get_vector_parameter_names(parent)))


def parent_scalar(parent, name):
    if isinstance(parent, unreal.MaterialInstance):
        return MEL.get_material_instance_scalar_parameter_value(parent, name)
    return MEL.get_material_default_scalar_parameter_value(parent, name)


def parent_vector(parent, name):
    if isinstance(parent, unreal.MaterialInstance):
        return MEL.get_material_instance_vector_parameter_value(parent, name)
    return MEL.get_material_default_vector_parameter_value(parent, name)


def same_color(a, b):
    return all(abs(getattr(a, c) - getattr(b, c)) <= TOL for c in "rgba")


for p in paths:
    mi = unreal.load_asset(p)
    if not isinstance(mi, unreal.MaterialInstanceConstant):
        print(p, "is not a material instance"); continue
    parent = mi.get_editor_property("parent")
    snames, vnames = parent_names(parent)
    red_s, red_v, kept, unknown = [], [], [], []
    svals = list(mi.get_editor_property("scalar_parameter_values"))
    vvals = list(mi.get_editor_property("vector_parameter_values"))
    for sp in svals:
        n = str(sp.get_editor_property("parameter_info").get_editor_property("name"))
        if n not in snames: unknown.append(n); continue
        if abs(sp.get_editor_property("parameter_value") - parent_scalar(parent, n)) <= TOL:
            (kept if n in keep else red_s).append(n)
    for vp in vvals:
        n = str(vp.get_editor_property("parameter_info").get_editor_property("name"))
        if n not in vnames: unknown.append(n); continue
        if same_color(vp.get_editor_property("parameter_value"), parent_vector(parent, n)):
            (kept if n in keep else red_v).append(n)
    print("%s (parent %s): equal to parent: %s%s%s" % (p.split("/")[-1], parent.get_name(), red_s + red_v or "none",
          "; kept on purpose: %s" % kept if kept else "", "; not a parent parameter: %s" % unknown if unknown else ""))
    if clear and (red_s or red_v):
        mi.set_editor_property("scalar_parameter_values", [sp for sp in svals if str(sp.get_editor_property("parameter_info").get_editor_property("name")) not in red_s])
        mi.set_editor_property("vector_parameter_values", [vp for vp in vvals if str(vp.get_editor_property("parameter_info").get_editor_property("name")) not in red_v])
        MEL.update_material_instance(mi)
        print("  cleared %d overrides (unsaved)" % (len(red_s) + len(red_v)))
