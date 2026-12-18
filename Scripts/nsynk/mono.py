r"""Token-lean command line for the Monolith MCP server (Unreal editor of this workspace; port from
its Monolith config, see the workspace guard below). NSYNK addition, see Docs/nsynk/readme.md.

Why: Monolith responses are big (compiled HLSL ~20 kB, discover ~8 kB, graph dumps 5-30 kB) and an agent pays for every
character it reads. This CLI calls Monolith directly over HTTP, does several calls in one go, and prints only what was
asked for. Full responses go to a file (--save) instead of the conversation.

    python mono.py sig set_module                      # cached action signatures (no live lookup, ~100 chars per hit)
    python mono.py call niagara get_module_inputs '{"asset_path":"/Game/..","emitter":"Sheets","module_node":"X"}' --pick inputs --grep Opacity
    python mono.py py D:/path/task.py                  # run_python on a file, prints only the script's output
    python mono.py nudge <system> <emitter> <module> --expect "DotSize.*1\.2"   # recompile literal changes + verify
    python mono.py hlsl <system> <emitter> "PocketSheet|DynamicParam" -C 1
    python mono.py diag <system>                       # errors/warnings, one line each
    python mono.py dirty /Game/MyFolder                # dirty packages under a prefix
    python mono.py save /Game/.../NS_PocketScanSim     # saves exactly these packages, nothing else
    python mono.py batch steps.json                    # many calls, one status line each, stops on first error
    python mono.py shot --box 600,200,1300,900 --scale 0.5    # HighResShot 1 of the active viewport -> small PNG + stats
    python mono.py capture <asset> niagara --seek 3    # preview capture with the warm-up capture done first
    python mono.py imgstat a.png --box 0,0,100,100 --box 200,0,300,100     # luminance stats per box, no image read

Tool names may be short: niagara -> niagara_query, editor -> editor_query, ...  PARAMS may be '@file.json'.
Exit code 1 on a Monolith error, so batches in a shell stop early with &&.
"""

import argparse
import glob
import json
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SIG_FILE = os.path.join(HERE, "monolith_actions.txt")


def _find_project():
    """The Unreal project folder: MONO_PROJECT, else the first folder with a .uproject above this file
    (mono.py inside <Project>/Plugins/Monolith) or above the current directory."""
    if os.environ.get("MONO_PROJECT"):
        return os.path.normpath(os.environ["MONO_PROJECT"])
    for start in (HERE, os.getcwd()):
        d = start
        while True:
            if glob.glob(os.path.join(d, "*.uproject")):
                return d
            parent = os.path.dirname(d)
            if parent == d:
                break
            d = parent
    return os.getcwd()


PROJECT = _find_project()


# ------------------------------------------------------------------------------------------------ workspace guard
# Several Plastic workspaces of one project can run an editor each (e.g. two agents). Every editor writes
# <its project>/Plugins/Monolith/Saved/.monolith_running (pid, port). This CLI only talks to the editor of the
# workspace it sits in: the port comes from that workspace's config, MONOLITH_URL must agree with it, and the
# process on the port must be an editor started with this workspace's .uproject. Override: MONO_GUARD=0.
def _config_port():
    port = None
    for ini in (os.path.join(PROJECT, "Plugins", "Monolith", "Config", "DefaultMonolith.ini"),
                os.path.join(PROJECT, "Saved", "Config", "WindowsEditor", "Monolith.ini")):
        try:
            m = re.findall(r"^\s*ServerPort\s*=\s*(\d+)", open(ini, encoding="utf-8", errors="replace").read(), re.M)
            if m:
                port = int(m[-1])
        except OSError:
            pass
    return port or 9316


class GuardError(Exception):
    pass


def _same_dir(a, b):
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def _guard():
    port = _config_port()
    url = os.environ.get("MONOLITH_URL") or "http://127.0.0.1:%d/mcp" % port
    if os.environ.get("MONO_GUARD") == "0":
        return url
    m = re.match(r"https?://(127\.0\.0\.1|localhost):(\d+)/", url)
    if not m or int(m.group(2)) != port:
        raise GuardError("workspace guard: MONOLITH_URL %s is not this workspace's editor (%s uses port %d)" % (url, PROJECT, port))
    sentinel = os.path.join(PROJECT, "Plugins", "Monolith", "Saved", ".monolith_running")
    try:
        sen = json.load(open(sentinel, encoding="utf-8"))
    except (OSError, ValueError):
        raise GuardError("workspace guard: no running editor for %s (no %s)" % (PROJECT, sentinel))
    if int(sen.get("port", -1)) != port:
        raise GuardError("workspace guard: the editor of %s listens on %s, config says %d" % (PROJECT, sen.get("port"), port))
    pid = int(sen["pid"])
    ok_file = sentinel + ".verified"
    try:
        if open(ok_file).read().strip() == "%d %d" % (pid, port):
            return url
    except OSError:
        pass
    import subprocess
    ns = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True).stdout
    owner = {int(l.split()[-1]) for l in ns.splitlines() if "LISTENING" in l and re.search(r"127\.0\.0\.1:%d\s" % port, l)}
    if owner != {pid}:
        raise GuardError("workspace guard: port %d belongs to %s, not to this workspace's editor (pid %d)" % (port, sorted(owner), pid))
    ps = subprocess.run(["powershell", "-NoProfile", "-Command",
                         "(Get-CimInstance Win32_Process -Filter 'ProcessId=%d').CommandLine" % pid],
                        capture_output=True, text=True).stdout
    up = glob.glob(os.path.join(PROJECT, "*.uproject"))
    if not up or not any(_same_dir(os.path.dirname(t.strip('"')), PROJECT) for t in re.findall(r'"[^"]+\.uproject"|\S+\.uproject', ps, re.I)):
        raise GuardError("workspace guard: editor pid %d was not started with %s: %s" % (pid, PROJECT, ps.strip()[:300]))
    open(ok_file, "w").write("%d %d" % (pid, port))
    return url


def _inside_project(path):
    p = os.path.normcase(os.path.abspath(path))
    root = os.path.normcase(os.path.abspath(PROJECT)) + os.sep
    return p.startswith(root)
SHOT_DIR = os.path.join(PROJECT, "Saved", "Screenshots", "WindowsEditor")
OUT_DIR = os.environ.get("MONO_OUT", os.path.join(os.environ.get("TEMP", HERE), "mono"))
TOOLS_NO_ACTION = {"monolith_discover", "monolith_guide", "monolith_status", "monolith_reindex", "monolith_update"}


class MonolithError(Exception):
    pass


# ------------------------------------------------------------------------------------------------------- transport
def rpc(tool, args, timeout=300):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": tool, "arguments": args}}).encode()
    req = urllib.request.Request(_guard(), data=body, headers={"Content-Type": "application/json",
                                                          "Accept": "application/json, text/event-stream"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
    if raw.startswith(("event:", "data:")):
        raw = "\n".join(l[5:].strip() for l in raw.splitlines() if l.startswith("data:"))
    data = json.loads(raw)
    if "error" in data:
        raise MonolithError(json.dumps(data["error"]))
    res = data["result"]
    text = "\n".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
    try:
        val = json.loads(text)
    except ValueError:
        val = text
    if res.get("isError") or (isinstance(val, dict) and (val.get("ok") is False or val.get("success") is False
                                                         or ("error" in val and len(val) <= 3))):
        raise MonolithError(text[:2000])
    return val


def ue_path(p):
    """Undo Git Bash (MSYS) path conversion: '/Game/X' arrives as 'C:/Program Files/Git/Game/X' when passed bare."""
    q = p.replace("\\", "/")
    m = re.match(r"^[A-Za-z]:/.*?/Git/((Game|Engine|Script|Plugins?|Temp|Memory)(/.*)?)$", q)
    return "/" + m.group(1) if m else p


def tool_name(t):
    if t in TOOLS_NO_ACTION or t.endswith("_query"):
        return t
    return t + "_query"


def call(tool, action=None, params=None, **kw):
    t = tool_name(tool)
    args = dict(kw)
    if action and t not in TOOLS_NO_ACTION:
        args = {"action": action, "params": params or {}}
    elif params:
        args.update(params)
    return rpc(t, args)


def load_params(s):
    if not s:
        return {}
    if s.startswith("@"):
        return json.load(open(s[1:], encoding="utf-8"))
    return json.loads(s)


# ------------------------------------------------------------------------------------------------------- output shaping
def pick(val, paths):
    """'a.b,c.0.d' -> {path: value}; '*' in a path maps over a list."""
    out = {}
    for p in paths.split(","):
        cur = [val]
        for key in p.split("."):
            nxt = []
            for v in cur:
                if key == "*" and isinstance(v, list):
                    nxt.extend(v)
                elif isinstance(v, dict) and key in v:
                    nxt.append(v[key])
                elif isinstance(v, list) and key.lstrip("-").isdigit() and -len(v) <= int(key) < len(v):
                    nxt.append(v[int(key)])
            cur = nxt
        out[p] = cur[0] if len(cur) == 1 else cur
    return out[paths] if len(out) == 1 else out


def render(val, grep=None, ctx=0, maxc=1500, save=None):
    text = val if isinstance(val, str) else json.dumps(val, ensure_ascii=False, separators=(",", ":"))
    if save:
        os.makedirs(os.path.dirname(os.path.abspath(save)) or ".", exist_ok=True)
        open(save, "w", encoding="utf-8", newline="\n").write(
            val if isinstance(val, str) else json.dumps(val, ensure_ascii=False, indent=1))
    if grep:
        lines = text.splitlines() if "\n" in text else re.split(r"(?<=[}\],])(?=[{\"])", text)
        rx = re.compile(grep, re.I)
        hit = [i for i, l in enumerate(lines) if rx.search(l)]
        keep = sorted({j for i in hit for j in range(max(0, i - ctx), min(len(lines), i + ctx + 1))})
        text = "\n".join(("%5d: " % (j + 1)) + lines[j].strip()[:300] for j in keep) or "(no match for %r)" % grep
        text += "\n[%d match(es) in %d lines]" % (len(hit), len(lines))
    if maxc and len(text) > maxc:
        text = text[:maxc] + "\n... [%d more chars%s]" % (len(text) - maxc, ", full: " + save if save else
                                                         "; use --save FILE, --pick or --grep")
    return text


# ------------------------------------------------------------------------------------------------------- signatures
def refresh_sigs():
    disc = call("monolith_discover")
    lines = []
    for ns in sorted(n["namespace"] for n in disc.get("namespaces", [])):
        d = call("monolith_discover", params={"namespace": ns, "detail": True})
        for a in d.get("actions", []):
            ps = []
            for k, p in (a.get("params") or {}).items():
                ty = p.get("type", "")
                s = k + ("*" if p.get("required") else "") + ("" if ty == "string" else ":" + ty)
                if "default" in p and not p.get("required"):
                    s += "=" + str(p["default"])
                ps.append(s)
            desc = re.sub(r"\s+", " ", a.get("description", ""))
            lines.append("%s.%s(%s) - %s" % (ns, a["action"], ", ".join(ps), desc[:160]))
    with open(SIG_FILE, "w", encoding="utf-8", newline="\n") as f:
        f.write("# generated by mono.py refresh - namespace.action(param* = required, :type, =default) - description\n")
        f.write("\n".join(lines) + "\n")
    return len(lines)


def sig(pattern, full=False):
    if not os.path.exists(SIG_FILE):
        print("building signature cache ...", file=sys.stderr)
        refresh_sigs()
    rx = re.compile(pattern, re.I)
    hits = [l.rstrip("\n") for l in open(SIG_FILE, encoding="utf-8") if not l.startswith("#") and rx.search(l)]
    if not full:
        hits = [h if len(h) < 260 else h[:257] + "..." for h in hits]
    return "\n".join(hits[:60]) + ("\n[%d more]" % (len(hits) - 60) if len(hits) > 60 else "") or "(no match)"


# ------------------------------------------------------------------------------------------------------- python
_HELPERS_ON_PATH = False


def run_py(src, args=(), unattended=True):
    global _HELPERS_ON_PATH
    if os.path.isfile(src) and not _inside_project(src) and os.environ.get("MONO_GUARD") != "0":
        raise GuardError("workspace guard: %s is outside this workspace (%s); copy the script into it" % (src, PROJECT))
    for a in args:
        if re.match(r"^[A-Za-z]:[\\/]", a) and not _inside_project(a) and os.environ.get("MONO_GUARD") != "0":
            raise GuardError("workspace guard: argument %s is outside this workspace (%s)" % (a, PROJECT))
    if not _HELPERS_ON_PATH:  # mono_helpers.py lives next to this file, outside the project's Content/Python
        here = HERE.replace("\\", "/")
        call("editor", "run_python", {"command": "import sys\nif %r not in sys.path: sys.path.insert(0, %r)" % (here, here),
                                      "unattended": True})
        _HELPERS_ON_PATH = True
    cmd = src
    if os.path.isfile(src):
        cmd = os.path.abspath(src).replace("\\", "/") + "".join(" " + a for a in args)
    try:
        r = call("editor", "run_python", {"command": cmd, "unattended": unattended})
    except MonolithError as e:
        try:
            msg = json.loads(str(e)).get("message", str(e))
        except ValueError:
            msg = str(e)
        tb = [l for l in msg.splitlines() if l.strip()]
        raise MonolithError("\n".join(tb[-12:]))
    out = "".join(o.get("output", "") for o in r.get("output", [])).replace("\r\n", "\n").rstrip()
    if r.get("result") not in (None, "None", ""):
        out += ("\n" if out else "") + "result: " + str(r["result"])
    return out


# ------------------------------------------------------------------------------------------------------- niagara
def diag(system, warnings=True):
    d = call("niagara", "get_system_diagnostics", {"asset_path": system})
    rows = ["E %s | %s | %s" % (e.get("emitter"), e.get("source"), e.get("message")) for e in d.get("errors", [])]
    if warnings:
        rows += ["W %s | %s | %s" % (w.get("emitter"), w.get("source"), w.get("message")[:160])
                 for w in d.get("warnings", [])]
    return "%d error(s), %d warning(s)" % (d.get("error_count", 0), d.get("warning_count", 0)) + \
        ("\n" + "\n".join(rows) if rows else "")


def compile_sys(system):
    call("niagara", "request_compile", {"asset_path": system})


def nudge(system, emitter, module, expect=None, ctx=0):
    """A literal / dynamic-input change does not recompile the emitter. Toggling one of ITS modules does."""
    for on in (False, True):
        call("niagara", "set_module_enabled", {"asset_path": system, "emitter": emitter, "module_node": module,
                                               "enabled": on})
        compile_sys(system)
    msg = "nudged %s/%s via %s" % (system.rsplit("/", 1)[-1], emitter, module)
    if expect:
        msg += "\n" + hlsl(system, emitter, expect, ctx)
    return msg


def hlsl(system, emitter, pattern, ctx=0, save=None):
    code = call("niagara", "get_compiled_gpu_hlsl", {"asset_path": system, "emitter": emitter})
    code = code.get("result", "") if isinstance(code, dict) else code
    return render(code, grep=pattern, ctx=ctx, maxc=4000, save=save)


# ------------------------------------------------------------------------------------------------------- packages
def dirty(prefixes=()):
    d = call("editor", "list_dirty_packages", {})
    pk = [p["package"] for p in d.get("dirty_packages", []) if not prefixes or p["package"].startswith(tuple(prefixes))]
    return "\n".join(pk) or "(none)"


def save(packages):
    r = call("editor", "save_packages", {"packages": list(packages)})
    rows = r.get("results") or r.get("packages") or r
    return render(rows, maxc=800)


# ------------------------------------------------------------------------------------------------------- images
def imgstat(path, boxes=(), scale=None, out=None):
    import numpy as np
    from PIL import Image
    im = Image.open(path).convert("RGB")
    a = np.asarray(im, np.float32) / 255.0
    lum = a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    rows = ["%s %dx%d" % (path, im.width, im.height)]
    for b in boxes or [None]:
        x0, y0, x1, y1 = b or (0, 0, im.width, im.height)
        L = lum[y0:y1, x0:x1]
        rows.append("box %s: mean %.4f p50 %.4f p95 %.4f max %.4f lit>0.05 %.1f%%" % (
            b or "full", L.mean(), np.percentile(L, 50), np.percentile(L, 95), L.max(), 100 * (L > 0.05).mean()))
    if out:
        if boxes and len(boxes) == 1:
            im = im.crop(boxes[0])
        if scale:
            im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.LANCZOS)
        im.save(out)
        rows.append("small copy: %s (%dx%d)" % (out, im.width, im.height))
    return "\n".join(rows)


def newest(pattern):
    files = glob.glob(pattern)
    return max(files, key=os.path.getmtime) if files else None


def shot(boxes=(), scale=0.5, out=None, timeout=30):
    before = newest(os.path.join(SHOT_DIR, "*.png"))
    t0 = time.time()
    run_py("import unreal\nunreal.SystemLibrary.execute_console_command(None, 'HighResShot 1')")
    while time.time() - t0 < timeout:
        f = newest(os.path.join(SHOT_DIR, "*.png"))
        if f and f != before and os.path.getmtime(f) >= t0 - 1:
            time.sleep(0.5)  # let the writer finish
            out = out or os.path.join(OUT_DIR, "shot_%s.png" % time.strftime("%H%M%S"))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            return imgstat(f, boxes, scale, out)
        time.sleep(0.5)
    raise MonolithError("no new screenshot in %s after %ds (editor viewport visible? PIE running?)" % (SHOT_DIR, timeout))


def capture(asset, kind, seek=0.0, res=(512, 512), boxes=(), scale=None, out=None, camera=None):
    out = os.path.abspath(out or os.path.join(OUT_DIR, "cap_%s.png" % time.strftime("%H%M%S")))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    p = {"asset_path": asset, "asset_type": kind, "seek_time": seek, "width": res[0], "height": res[1],
         "output_path": out.replace("\\", "/")}
    if camera:
        p["camera"] = camera
    call("editor", "capture_scene_preview", p)  # warm-up: the first capture after a compile comes back black
    call("editor", "capture_scene_preview", p)
    return imgstat(out, boxes, scale, out if (scale or len(boxes) == 1) else None)


# ------------------------------------------------------------------------------------------------------- batch
def batch(steps):
    """steps: [{"tool":..,"action":..,"params":{..},"pick":"..","grep":"..","note":".."}] or
    [{"py":"file.py"}], [{"nudge":[sys,emitter,module],"expect":".."}], [{"save":[pkgs]}], [{"compile":sys}]"""
    lines = []
    for i, s in enumerate(steps, 1):
        tag = s.get("note") or s.get("action") or next(iter(s))
        try:
            if "py" in s:
                r = run_py(s["py"], s.get("args", []))
            elif "nudge" in s:
                r = nudge(*s["nudge"], expect=s.get("expect"))
            elif "save" in s:
                r = save(s["save"])
            elif "compile" in s:
                compile_sys(s["compile"])
                r = "compile requested"
            else:
                v = call(s["tool"], s.get("action"), s.get("params"))
                if s.get("pick"):
                    v = pick(v, s["pick"])
                r = render(v, s.get("grep"), maxc=s.get("max", 300))
        except (MonolithError, OSError) as e:
            lines.append("%2d FAIL %s: %s" % (i, tag, str(e)[:600]))
            lines.append("stopped; %d of %d steps done" % (i - 1, len(steps)))
            return "\n".join(lines), False
        r = r if isinstance(r, str) else json.dumps(r)
        lines.append("%2d ok   %s%s" % (i, tag, (": " + r) if r and not s.get("quiet") else ""))
    return "\n".join(lines), True


# ------------------------------------------------------------------------------------------------------- cli
def boxes_arg(v):
    return [tuple(int(x) for x in b.split(",")) for b in (v or [])]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("call"); c.add_argument("tool"); c.add_argument("action", nargs="?"); c.add_argument("params", nargs="?")
    c.add_argument("--pick"); c.add_argument("--grep"); c.add_argument("-C", type=int, default=0)
    c.add_argument("--max", type=int, default=1500); c.add_argument("--save")
    c = sp.add_parser("sig"); c.add_argument("pattern"); c.add_argument("--full", action="store_true")
    sp.add_parser("refresh")
    c = sp.add_parser("py"); c.add_argument("src"); c.add_argument("args", nargs="*")
    c.add_argument("--max", type=int, default=3000); c.add_argument("--dialogs", action="store_true")
    c = sp.add_parser("diag"); c.add_argument("system"); c.add_argument("--errors-only", action="store_true")
    c = sp.add_parser("compile"); c.add_argument("system")
    c = sp.add_parser("nudge"); c.add_argument("system"); c.add_argument("emitter"); c.add_argument("module")
    c.add_argument("--expect"); c.add_argument("-C", type=int, default=0)
    c = sp.add_parser("hlsl"); c.add_argument("system"); c.add_argument("emitter"); c.add_argument("pattern")
    c.add_argument("-C", type=int, default=0); c.add_argument("--save")
    c = sp.add_parser("dirty"); c.add_argument("prefix", nargs="*")
    c = sp.add_parser("save"); c.add_argument("packages", nargs="+")
    c = sp.add_parser("batch"); c.add_argument("file")
    for name in ("shot", "capture", "imgstat"):
        c = sp.add_parser(name)
        if name == "capture":
            c.add_argument("asset"); c.add_argument("kind"); c.add_argument("--seek", type=float, default=0.0)
            c.add_argument("--res", default="512,512"); c.add_argument("--camera", help='JSON {"location":[..],"rotation":[..],"fov":60}')
        if name == "imgstat":
            c.add_argument("file")
        c.add_argument("--box", action="append"); c.add_argument("--scale", type=float); c.add_argument("--out")
    a = ap.parse_args()
    for k in ("system", "asset"):
        if getattr(a, k, None):
            setattr(a, k, ue_path(getattr(a, k)))
    for k in ("prefix", "packages"):
        if getattr(a, k, None):
            setattr(a, k, [ue_path(x) for x in getattr(a, k)])

    ok = True
    try:
        if a.cmd == "call":
            v = call(a.tool, a.action, load_params(a.params))
            if a.pick:
                v = pick(v, a.pick)
            print(render(v, a.grep, a.C, a.max, a.save))
        elif a.cmd == "sig":
            print(sig(a.pattern, a.full))
        elif a.cmd == "refresh":
            print("%d actions -> %s" % (refresh_sigs(), SIG_FILE))
        elif a.cmd == "py":
            print(render(run_py(a.src, a.args, not a.dialogs) or "(no output)", maxc=a.max))
        elif a.cmd == "diag":
            print(diag(a.system, not a.errors_only))
        elif a.cmd == "compile":
            compile_sys(a.system); print(diag(a.system, False))
        elif a.cmd == "nudge":
            print(nudge(a.system, a.emitter, a.module, a.expect, a.C))
        elif a.cmd == "hlsl":
            print(hlsl(a.system, a.emitter, a.pattern, a.C, a.save))
        elif a.cmd == "dirty":
            print(dirty(a.prefix))
        elif a.cmd == "save":
            print(save(a.packages))
        elif a.cmd == "batch":
            text, ok = batch(json.load(open(a.file, encoding="utf-8")))
            print(text)
        elif a.cmd == "shot":
            print(shot(boxes_arg(a.box), a.scale if a.scale else 0.5, a.out))
        elif a.cmd == "capture":
            print(capture(a.asset, a.kind, a.seek, [int(x) for x in a.res.split(",")], boxes_arg(a.box), a.scale,
                          a.out, json.loads(a.camera) if a.camera else None))
        elif a.cmd == "imgstat":
            print(imgstat(a.file, boxes_arg(a.box), a.scale, a.out))
    except MonolithError as e:
        print("ERROR " + str(e)[:3000])
        ok = False
    except GuardError as e:
        print("ERROR " + str(e))
        ok = False
    except urllib.error.URLError as e:
        print("ERROR Monolith not reachable for %s (%s) - editor running with the Monolith plugin?" % (PROJECT, e.reason))
        ok = False
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
