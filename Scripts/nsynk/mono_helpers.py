"""Small helpers for editor scripts run through Monolith (editor_query run_python / Scripts/nsynk/mono.py py <file>).

Goal: short task scripts with short output. Import, do the work, end with one out(...) line:

    from mono_helpers import *
    a = actor("ParticleScanner", below_z=-1000)
    n = comp(a, cls=unreal.NiagaraComponent)
    out(active=n.is_active(), rot=props(comp(a, "AsteroidRotator"), "relative_rotation"))

Rules baked in (see Docs/nsynk/editor-python-gotchas.md):
- save() saves exactly the packages named, never "save all" (other people's dirty packages stay untouched).
- save() refuses while PIE runs (saving during PIE crashed the editor).
- dirty_mark() before and only_recompiled_clean(<edited assets>) after a material or material function edit: materials that were only
  recompiled must not stay marked as unsaved (Miro, 2026-12-16).
- out() prints one compact JSON line, values stringified and truncated, so a stray UObject can't flood the output.
"""

import json

import unreal

EAL = unreal.EditorAssetLibrary
MAX_VALUE = 300


# --------------------------------------------------------------------------------------------------------- output
def _plain(v, depth=0):
    if isinstance(v, (bool, int, str)) or v is None:
        return v if not isinstance(v, str) or len(v) <= MAX_VALUE else v[:MAX_VALUE] + "..."
    if isinstance(v, float):
        return round(v, 5)
    if isinstance(v, dict):
        return {str(k): _plain(x, depth + 1) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)) or (hasattr(v, "__iter__") and isinstance(v, unreal.Array)):
        v = list(v)
        tail = ["... +%d" % (len(v) - 50)] if len(v) > 50 else []
        return [_plain(x, depth + 1) for x in v[:50]] + tail
    if isinstance(v, unreal.Object):
        return v.get_path_name()
    for attr in ("x", "r"):  # Vector / Rotator / LinearColor style structs -> short lists
        if hasattr(v, attr):
            keys = {"x": ("x", "y", "z", "w"), "r": ("r", "g", "b", "a")}[attr]
            vals = [getattr(v, k) for k in keys if hasattr(v, k)]
            if all(isinstance(x, (int, float)) for x in vals):
                return [round(float(x), 4) for x in vals]
    if isinstance(v, unreal.Rotator):
        return [round(v.roll, 4), round(v.pitch, 4), round(v.yaw, 4)]
    s = str(v)
    return s if len(s) <= MAX_VALUE else s[:MAX_VALUE] + "..."


def out(*args, **kw):
    """Print one compact JSON line: out(obj) or out(key=value, ...)."""
    v = args[0] if len(args) == 1 and not kw else (dict(kw, _args=list(args)) if args else kw)
    print(json.dumps(_plain(v), ensure_ascii=False, separators=(",", ":")))


# --------------------------------------------------------------------------------------------------------- state
def in_pie():
    return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_game_world() is not None


def console(cmd):
    unreal.SystemLibrary.execute_console_command(None, cmd)


def cvar(name):
    return unreal.SystemLibrary.get_console_variable_float_value(name)


# --------------------------------------------------------------------------------------------------------- assets
def load(path):
    a = unreal.load_asset(path)
    if a is None:
        raise ValueError("asset not found: " + path)
    return a


def find_assets(path, cls=None, name=None, recursive=True):
    """Asset paths under a folder, optionally filtered by class name ('NiagaraSystem') or a name substring."""
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    res = []
    for d in ar.get_assets_by_path(path, recursive=recursive):
        if cls and str(d.asset_class_path.asset_name) != cls:
            continue
        if name and name.lower() not in str(d.asset_name).lower():
            continue
        res.append(str(d.package_name))
    return sorted(res)


def dirty(prefix=""):
    pk = [p.get_name() for p in unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages()
          + unreal.EditorLoadingAndSavingUtils.get_dirty_map_packages()]
    return sorted(p for p in pk if p.startswith(prefix))


def _dirty_content():
    return {p.get_name(): p for p in unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages()}


def dirty_mark():
    """Remember what is unsaved now; call before editing a material or material function. See only_recompiled_clean()."""
    unreal._nsynk_dirty_mark = set(_dirty_content())


def only_recompiled_clean(*keep):
    """Clear the unsaved flag on materials that became dirty since dirty_mark() only because something they use was recompiled.

    keep: the assets that really were edited; they stay dirty until saved. Whatever was dirty before dirty_mark() stays dirty too
    (someone's own edits). Only Material, MaterialInstance and MaterialFunction packages are touched. Compiled shaders live in the
    DDC, so these packages never need saving. Returns the number of cleared packages.
    """
    before = getattr(unreal, "_nsynk_dirty_mark", None)
    if before is None:
        raise RuntimeError("call dirty_mark() before the edit")
    keep = {str(k).split(".")[0] for k in keep}
    sub = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)
    n = 0
    for name in _dirty_content():
        if name in before or name in keep:
            continue
        a = unreal.load_asset(name)
        if isinstance(a, (unreal.MaterialInterface, unreal.MaterialFunctionInterface)) and sub.set_dirty_flag(a, False):
            n += 1
    return n


def release(g):
    """Last line of a script that deleted nodes or looped over many objects: release(globals()).

    Script variables live on in the editor's Python after the script ends. If they still point to deleted objects, the next
    garbage collection (for example inside recompile_material) crashes the editor (access violation at 0x...7465736c6f18).
    """
    import gc
    import types
    for k in [k for k, v in g.items() if not k.startswith("__") and not isinstance(v, (types.ModuleType, types.FunctionType, type))]:
        del g[k]
    gc.collect()


def save(*paths):
    """Save exactly these assets/packages. Returns {path: True/False}."""
    if in_pie():
        raise RuntimeError("PIE is running - saving now can crash the editor; stop PIE first")
    return {p: bool(EAL.save_asset(p, only_if_is_dirty=False)) for p in paths}


# --------------------------------------------------------------------------------------------------------- objects
def props(obj, *names):
    """{name: value} for editor properties; a single name returns the bare value."""
    vals = {n: obj.get_editor_property(n) for n in names}
    return vals[names[0]] if len(names) == 1 else vals


def setp(obj, **kw):
    """Set editor properties, return the read-back values (catches silently ignored writes)."""
    for k, v in kw.items():
        obj.set_editor_property(k, v)
    return {k: _plain(obj.get_editor_property(k)) for k in kw}


def actors(label=None, cls=None, below_z=None, above_z=None):
    sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    res = []
    for a in sub.get_all_level_actors():
        if label and label.lower() not in a.get_actor_label().lower():
            continue
        if cls and not isinstance(a, cls):
            continue
        z = a.get_actor_location().z
        if (below_z is not None and z >= below_z) or (above_z is not None and z <= above_z):
            continue
        res.append(a)
    return res


def actor(label, **kw):
    """Exactly one actor whose label contains `label` (raises if 0 or several - add below_z/above_z/cls)."""
    hits = actors(label, **kw)
    if len(hits) != 1:
        raise ValueError("%d actors match %r: %s" % (len(hits), label, [h.get_actor_label() for h in hits[:10]]))
    return hits[0]


def comp(a, name=None, cls=None):
    """Component of an actor by object name and/or class (first match)."""
    for c in a.get_components_by_class(cls or unreal.ActorComponent):
        if name is None or c.get_name() == name:
            return c
    raise ValueError("no component %s/%s on %s" % (name, cls, a.get_actor_label()))


def niagara_user(nc, **values):
    """Set Niagara user parameters on a component by Python type: float, int, bool, Vector, LinearColor."""
    for k, v in values.items():
        if isinstance(v, bool):
            nc.set_variable_bool(k, v)
        elif isinstance(v, int):
            nc.set_variable_int(k, v)
        elif isinstance(v, float):
            nc.set_variable_float(k, v)
        elif isinstance(v, unreal.LinearColor):
            nc.set_variable_linear_color(k, v)
        elif isinstance(v, unreal.Vector):
            nc.set_variable_vec3(k, v)
        else:
            raise TypeError("%s: unsupported type %s" % (k, type(v).__name__))


__all__ = ["unreal", "out", "in_pie", "console", "cvar", "load", "find_assets", "dirty", "save", "dirty_mark",
           "only_recompiled_clean", "release", "props", "setp",
           "actors", "actor", "comp", "niagara_user"]
