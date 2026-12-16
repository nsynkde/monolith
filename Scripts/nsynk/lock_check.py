"""Who has these files locked in source control? Runs inside Unreal: mono.py py lock_check.py <file, folder or /Game path> ...
Uses the editor's source control connection. Prints one line per file that is locked by someone else or not at the
newest revision, then a summary. Check this BEFORE editing a file (rule: Docs/nsynk/agent-guide.md)."""
import os, sys, unreal

ROOT = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())


def files_of(arg):
    p = arg.replace("\\", "/")
    if p.startswith("/Game/"):
        base = ROOT + "Content/" + p[6:].split(".")[0]
        hits = [base + e for e in (".uasset", ".umap") if os.path.exists(base + e)]
        p = hits[0] if hits else base
    elif not os.path.isabs(p):
        p = ROOT + p
    if os.path.isdir(p):
        return [os.path.join(d, f).replace("\\", "/") for d, _, fs in os.walk(p) for f in fs]
    if not os.path.exists(p):
        print("NOT FOUND", arg)
        return []
    return [p]


S = unreal.SourceControl
if not (S.is_enabled() and S.is_available()):
    print("UNKNOWN: source control is not connected in this editor")
else:
    files = [f for a in sys.argv[1:] for f in files_of(a)]
    locked = old = unknown = 0
    for i in range(0, len(files), 200):
        for f, s in zip(files[i:i + 200], S.query_file_states(files[i:i + 200])):
            name = f[len(ROOT):] if f.startswith(ROOT) else f
            if not s.is_valid:
                unknown += 1; print("UNKNOWN", name)
            elif s.is_checked_out_other:
                locked += 1; print("LOCKED by %s: %s" % (s.checked_out_other or "someone else", name))
            elif s.is_source_controlled and not s.is_current:
                old += 1; print("NOT NEWEST", name)
    print("%d files: %d locked by others, %d not at the newest revision, %d unknown" % (len(files), locked, old, unknown))
