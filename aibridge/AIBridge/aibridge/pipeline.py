"""AI pipeline: a hidden FreeCAD (the worker) runs and checks every AI step; the user's window only receives the
finished objects and unpacks them one per event-loop turn, so it never rebuilds anything and never freezes.

Worker side: watch() collects what one bridge call created, changed (data or colours) and deleted; pack() writes it
to a file. GUI side: Applier unpacks those files in order, one object per tick, inside an undo transaction per step.
Storeys and the site are containers nobody draws: only their membership travels; their merged shapes are refreshed
once when the AI's turn ends (refresh_containers)."""
import json
import os
import pickle
import time

import FreeCAD

CONTAINERS = ("BuildingPart", "_Site")
FAST_FORWARD = 3      # steps waiting in the window before it stops animating and jumps ahead
SLICE_S = (0.04, 0.1)  # seconds of unpacking between two redraws: normal, fast-forward
OPEN_TRIES = 3        # hand-overs of the model to the worker before the window gives up and says so
CONTAINER_PROPS = ("Group", "Label", "Placement", "Height", "Elevation", "LevelOffset", "IfcType", "Terrain")


def _kind(o):
    return type(getattr(o, "Proxy", None)).__name__


def is_container(o):
    return _kind(o) in CONTAINERS


# ------------------------------------------------------------------ worker: collect one call's changes
class _AppWatch:
    def __init__(self, dn):
        self.dn, self.created, self.changed, self.deleted = dn, [], set(), []

    def slotCreatedObject(self, o):
        if o.Document.Name == self.dn:
            self.created.append(o.Name)

    def slotChangedObject(self, o, prop):
        if o.Document.Name == self.dn:
            self.changed.add(o.Name)

    def slotDeletedObject(self, o):
        if o.Document.Name == self.dn:
            self.deleted.append(o.Name)


VIEW_KEYS = ("Visibility", "ShapeAppearance", "DiffuseColor", "ShapeColor", "Transparency", "LineColor", "LineWidth",
             "PointColor", "DisplayMode", "TextureImage")


def _view_print(o):
    # what a person sees of an object; a Gui document observer is not safe here (it crashed reading a view
    # provider that was still being built), so a before/after comparison finds colour-only changes instead
    vo = getattr(o, "ViewObject", None)
    if vo is None:
        return None
    out = []
    for k in VIEW_KEYS:
        try:
            v = getattr(vo, k)
        except Exception:
            continue
        if k == "ShapeAppearance":   # material objects print the same whatever their colour
            v = [(tuple(m.DiffuseColor), tuple(m.AmbientColor), tuple(m.SpecularColor), tuple(m.EmissiveColor),
                  m.Shininess, m.Transparency, getattr(m, "Name", "")) for m in v]
        out.append(v)
    return hash(tuple(str(x) for x in out))


def _prop_print(o, prop):
    try:
        return bytes(o.dumpPropertyContent(prop, Compression=0))
    except Exception:
        return None      # cannot be compared: counts as changed


class _NetWatch(_AppWatch):
    """For a read-only tool: only what is different afterwards counts (a storey may refresh its merged shape, which
    never travels). Visibility is left out: the AI hides things in its own copy for pictures; show/hide travel."""

    def __init__(self, dn):
        _AppWatch.__init__(self, dn)
        self.was, self.fresh = {}, set()

    def slotCreatedObject(self, o):
        _AppWatch.slotCreatedObject(self, o)
        if o.Document.Name == self.dn:
            self.fresh.add(o.Name)

    def slotBeforeChangeObject(self, o, prop):
        if o.Document.Name == self.dn and o.Name not in self.fresh and (o.Name, prop) not in self.was:
            self.was[(o.Name, prop)] = _prop_print(o, prop)

    def settle(self, d):
        seen = set(n for n, _ in self.was)
        keep = set(n for n in self.changed if n in self.fresh or n not in seen)
        for (n, p), v in self.was.items():
            o = d.getObject(n)
            if o is None or p == "Visibility" or (is_container(o) and p not in CONTAINER_PROPS):
                continue
            if v is None or _prop_print(o, p) != v:
                keep.add(n)
        self.changed = keep


class Watch:
    """Attach for one bridge call: what it created, changed (data or view) and deleted in the active document.
    net=True (read-only tools): values put back and view-only changes do not count."""

    def __init__(self, d, net=False):
        self.d, self.net = d, net
        self.before = set(o.Name for o in d.Objects)
        self.app = (_NetWatch if net else _AppWatch)(d.Name)
        self.views = {o.Name: _view_print(o) for o in d.Objects} if FreeCAD.GuiUp and not net else {}
        self.view_changed = set()
        FreeCAD.addDocumentObserver(self.app)

    def stop(self):
        try:
            FreeCAD.removeDocumentObserver(self.app)
        except Exception:
            pass
        if self.app.dn not in FreeCAD.listDocuments():
            return
        if self.net:
            self.app.settle(self.d)
        for n, fp in self.views.items():
            o = self.d.getObject(n)
            if o is not None and _view_print(o) != fp:
                self.view_changed.add(n)

    def split(self):
        """(new, replaced, changed, deleted) by what exists now: a name freed and used again in one call is a new
        object that replaces the old one; a scratch object made and removed is nothing."""
        alive = lambda n: self.d.getObject(n) is not None
        new = [n for n in dict.fromkeys(self.app.created) if alive(n)]
        replaced = [n for n in new if n in self.before]
        changed = sorted(n for n in (self.app.changed | self.view_changed) - set(new) if alive(n))
        deleted = [n for n in dict.fromkeys(self.app.deleted) if n in self.before and not alive(n)]
        return new, replaced, changed, deleted

    def empty(self):
        return not any(self.split())


def _sketch_blob(blob):
    """A sketch unpacks cleanly only with its geometry before its constraints (else FreeCAD reports 'invalid
    constraint indices') and without its empty InternalShape file ('Reading failed ... 0 bytes'); FreeCAD rebuilds
    the internal shape itself."""
    import io, re, zipfile
    zin = zipfile.ZipFile(io.BytesIO(blob))
    xml = zin.read("Persistence.xml").decode("utf-8")
    block = lambda name: re.search(r'[ \t]*<Property name="%s".*?</Property>\n?' % name, xml, re.S)
    inner = block("InternalShape")
    if inner:
        xml = xml[:inner.start()] + xml[inner.end():]
        xml = re.sub(r'(<Properties Count=")(\d+)', lambda m: m.group(1) + str(int(m.group(2)) - 1), xml, count=1)
    con = block("Constraints")
    if con:
        text = con.group(0)
        xml = xml[:con.start()] + xml[con.end():]
        after = None
        for name in ("Geometry", "ExternalGeometry", "ExternalGeo"):
            m = block(name)
            if m and (after is None or m.end() > after):
                after = m.end()
        xml = xml[:after] + text + xml[after:] if after is not None else xml[:con.start()] + text + xml[con.start():]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            if info.filename.endswith(".InternalShape.bin"):
                continue
            zout.writestr(info, xml.encode("utf-8") if info.filename == "Persistence.xml" else zin.read(info.filename))
    return out.getvalue()


def pack(d, w, path, meta):
    """Write what call `w` did to `path`: new objects first (so links resolve), then the changed ones."""
    created, replaced, changed, deleted = w.split()
    order = created + changed
    objs = {}
    for n in order:
        o = d.getObject(n)
        rec = {"type": o.TypeId, "new": n in created, "label": o.Label}
        org = getattr(o, "Origin", None) if "Origin" in o.PropertiesList else None
        if rec["new"] and org is not None:  # a Part/Body makes its own origin: the window pairs them by role
            rec["origin"] = {"name": org.Name, "roles": {f.Role: f.Name for f in org.OriginFeatures}}
        if is_container(o):
            rec["props"] = {}
            for p in CONTAINER_PROPS:
                if p in o.PropertiesList:
                    v = getattr(o, p)
                    if p == "Group":
                        v = [x.Name for x in v]
                    elif p == "Terrain":
                        v = v.Name if v is not None else None
                    elif p == "Placement":
                        v = ("placement", tuple(v.Base), tuple(v.Rotation.Q))
                    elif hasattr(v, "Value"):
                        v = v.Value
                    rec["props"][p] = v
            rec["proxy"] = (type(o.Proxy).__module__, type(o.Proxy).__name__) if rec["new"] else None
        else:
            rec["app"] = bytes(o.dumpContent())
            if o.TypeId == "Sketcher::SketchObject":
                rec["app"] = _sketch_blob(rec["app"])
        vo = getattr(o, "ViewObject", None)
        if vo is not None and is_container(o):
            # a whole view blob would replace the Site/storey view helper and replay its sun-diagram settings on
            # an unattached one (thousands of errors a run); plain settings are enough
            rec["vprops"] = {}
            for p in CONTAINER_VIEW_PROPS:
                if p in vo.PropertiesList:
                    v = getattr(vo, p)
                    v = v.Value if hasattr(v, "Value") else (tuple(v) if isinstance(v, (tuple, list)) else v)
                    if isinstance(v, (bool, int, float, str, tuple)):
                        rec["vprops"][p] = v
        elif vo is not None:
            try:
                rec["view"] = bytes(vo.dumpContent())
            except Exception:
                pass
        objs[n] = rec
    meta = json.loads(json.dumps(meta, default=str))   # plain data only: the window loads no classes
    data = {"meta": meta, "order": order, "objs": objs, "replaced": replaced, "deleted": deleted}
    tmp = path + ".part"
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
        pickle.dump(data, f, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(tmp, path)
    return len(data["order"]), len(data["deleted"])


class _PlainUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        raise pickle.UnpicklingError("step files hold plain data only, not %s.%s" % (module, name))


def load_step(path):
    """Window: read a step file without running anything from it (a plain pickle.load would)."""
    with open(path, "rb") as f:
        data = _PlainUnpickler(f).load()
    if not isinstance(data, dict) or not {"meta", "order", "objs", "deleted"} <= set(data):
        raise ValueError("not a step file")
    return data


def private_dir(path):
    """The pipe folder holds the model copy and the step files: for this user only."""
    os.makedirs(path, mode=0o700, exist_ok=True)
    try:
        if os.stat(path).st_mode & 0o077:
            os.chmod(path, 0o700)
    except OSError as e:
        FreeCAD.Console.PrintLog("pipeline: %s not made private: %s\n" % (path, e))


# ------------------------------------------------------------------ GUI: unpack, one object per tick
def _set_container(d, o, props):
    for p, v in props.items():
        try:
            if p == "Group":
                v = [x for x in (d.getObject(n) for n in v) if x is not None]
            elif p == "Terrain":
                v = d.getObject(v) if v else None
            elif isinstance(v, tuple) and v and v[0] == "placement":
                v = FreeCAD.Placement(FreeCAD.Vector(*v[1]), FreeCAD.Rotation(*v[2]))
            setattr(o, p, v)
        except Exception as e:
            FreeCAD.Console.PrintLog("pipeline: %s.%s not set: %s\n" % (o.Name, p, e))


CONTAINER_VIEW_PROPS = ("Visibility", "DisplayMode", "ShapeColor", "LineColor", "LineWidth", "Transparency",
                        "ShowLevel", "ShowLabel", "FontSize", "FontName", "TextColor", "OverrideUnit", "ShowUnit",
                        "AutoWorkingPlane", "DoubleClickActivates", "ShowCompass", "SolarDiagram",
                        "ShowSunPosition", "Selectable", "LineStyle", "ChildrenOverride", "ChildrenShapeColor")


def _new_container(d, n, rec):
    mod, cls = rec.get("proxy") or (None, None)
    o = d.addObject(rec["type"], n)
    if mod:
        import importlib
        m = importlib.import_module(mod)
        getattr(m, cls)(o)
        if FreeCAD.GuiUp:
            vp = {"ArchBuildingPart": "ViewProviderBuildingPart", "ArchSite": "_ViewProviderSite"}.get(mod)
            if vp and hasattr(m, vp):
                getattr(m, vp)(o.ViewObject)
                attach_containers(d, [o])
    return o


# what attach() creates on each BIM container view helper; without it every update raised (3,859 tracebacks a run)
_ATTACHED = {"_ViewProviderSite": "Object", "ViewProviderBuildingPart": "mat", "ViewProviderText": "text_wld",
             "_ViewProviderWall": "fset", "ViewProviderWire": "color", "ViewProviderLabel": "text_wld",
             "ViewProviderDimensionBase": "text_wld", "ViewProviderDraft": "Object",
             "ViewProviderDraftAnnotation": "Object"}
_NEED = {}


def _attach_mark(cls):
    """The attribute attach() leaves on a view helper of this class or of the class it is built on (a BSpline,
    Bezier curve or fillet is a Wire; labels and dimensions are annotations), or None."""
    if cls not in _NEED:
        _NEED[cls] = next((_ATTACHED[c.__name__] for c in cls.__mro__ if c.__name__ in _ATTACHED), None)
    return _NEED[cls]


def attach_containers(d, objs=None):
    """Window: view helpers (BIM Site/storey, Draft text and wire, wall) restored by a landing step are fresh
    instances FreeCAD never attached: attach them once (the attribute in _ATTACHED marks an attached one)."""
    if not FreeCAD.GuiUp:
        return 0
    n = 0
    for o in objs or d.Objects:
        vo = getattr(o, "ViewObject", None)
        p = getattr(vo, "Proxy", None) if vo is not None else None
        need = _attach_mark(type(p)) if p is not None else None
        if need and not hasattr(p, need):
            try:
                p.attach(vo)
                n += 1
            except Exception as e:
                FreeCAD.Console.PrintLog("pipeline: attach %s: %s\n" % (o.Name, e))
    return n


def _translate(blob, names):
    """Object references inside a packed object, from the worker's names to this window's (they can differ: the
    worker reuses names freed by scratch objects that never reach the window)."""
    if not names:
        return blob
    import io, re, zipfile
    zin = zipfile.ZipFile(io.BytesIO(blob))
    xml = zin.read("Persistence.xml").decode("utf-8")
    alt = "|".join(re.escape(k) for k in sorted(names, key=len, reverse=True))
    # links only (<Link value|obj=, <LinkSub value=, <XLink ... name=): an enumeration entry or a sub-element name
    # that reads like an object name is not a reference
    link = re.compile(r'(<(?:Link|LinkSub)\s+(?:value|obj)="|<XLink\s(?:[^>]*?\s)?name=")(%s)(?=")' % alt)
    new = link.sub(lambda m: m.group(1) + names[m.group(2)], xml)
    ident = re.compile(r'(?<![\w.])(%s)(?=\.)' % alt)       # Wall.Height, not Outer.Wall.Height
    new = re.sub(r'(<Expression\s[^>]*?\sexpression=")([^"]*)',
                 lambda m: m.group(1) + ident.sub(lambda i: names[i.group(1)], m.group(2)), new)
    if new == xml:
        return blob
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            zout.writestr(info, new.encode("utf-8") if info.filename == "Persistence.xml" else zin.read(info.filename))
    return out.getvalue()


_POOL = [bytearray(1 << 20)]


def _feed(blob):
    """FreeCAD 1.1.4's restoreContent never lets go of the buffer it is given, so a fresh bytearray per object stayed
    in memory for good. One shared buffer is held instead; what stays behind per call is a ~200-byte view of it."""
    n = len(blob)
    if n > len(_POOL[0]):
        _POOL[0] = bytearray(max(n, 2 * len(_POOL[0])))
    _POOL[0][:n] = blob
    return memoryview(_POOL[0])[:n]


def steps(d, data, names=None):
    """Generator: apply one packed step to document d, yielding after each object so the window can redraw.
    names: worker name -> window name, kept by the caller for the whole session."""
    names = {} if names is None else names
    objs = data["objs"]
    g = lambda n: names.get(n, n)
    for n in data.get("replaced", ()):            # the same name, another object: the old one goes first
        if d.getObject(g(n)) is not None:
            d.removeObject(g(n))
        names.pop(n, None)
    owned = set()       # a new Part's or Body's own origin objects: the worker lists them first, the Part makes them
    for rec in objs.values():
        if rec["new"] and rec.get("origin"):
            owned.update([rec["origin"]["name"]] + list(rec["origin"]["roles"].values()))
    for n in data["order"]:                       # create first: links and groups point at objects of this step
        rec = objs[n]
        if not rec["new"] or n in owned:
            continue
        if "props" in rec:
            o = _new_container(d, n, rec)
        else:
            o = d.addObject(rec["type"], n)
        if o.Name != n:
            names[n] = o.Name
        org = rec.get("origin")
        if org and getattr(o, "Origin", None) is not None:
            names[org["name"]] = o.Origin.Name
            mine = {f.Role: f.Name for f in o.Origin.OriginFeatures}
            for role, wn in org["roles"].items():
                if role in mine:
                    names[wn] = mine[role]
        yield n
    for n in data["order"]:
        rec = objs[n]
        o = d.getObject(g(n))
        if o is None:
            continue
        if o.TypeId != rec["type"]:
            raise RuntimeError("%s is a %s here but a %s in the worker: out of step" % (o.Name, o.TypeId, rec["type"]))
        if "props" in rec:
            props = dict(rec["props"])
            if "Group" in props:
                props["Group"] = [g(x) for x in props["Group"]]
            if props.get("Terrain"):
                props["Terrain"] = g(props["Terrain"])
            _set_container(d, o, props)
        else:
            o.restoreContent(_feed(_translate(rec["app"], names)))
        if rec.get("vprops") and getattr(o, "ViewObject", None) is not None:
            for p, v in rec["vprops"].items():
                try:
                    if p in o.ViewObject.PropertiesList and getattr(o.ViewObject, p) != v:
                        setattr(o.ViewObject, p, v)
                except Exception:
                    pass
        if rec.get("view") and getattr(o, "ViewObject", None) is not None:
            try:
                o.ViewObject.restoreContent(_feed(_translate(rec["view"], names)))
            except Exception as e:
                FreeCAD.Console.PrintLog("pipeline: view of %s not restored: %s\n" % (n, e))
            attach_containers(d, [o])   # the restored view helper of a Site/storey is a fresh, unattached one
        if o.Label != rec["label"]:
            o.Label = rec["label"]
        yield n
    for n in data["deleted"]:
        if d.getObject(g(n)) is not None:
            d.removeObject(g(n))
            names.pop(n, None)
            yield n
    # the shapes came finished: nothing here may rebuild them, including what unpacking touched in passing (a
    # door's sketch when the door was restored); storeys and site are refreshed on save
    for o in d.Objects:
        if "Touched" in o.State and not is_container(o):
            try:
                o.purgeTouched()
            except Exception:
                pass


def apply_now(d, data, names=None):
    """Apply a whole packed step at once (tests; the GUI uses Applier to spread it over event-loop turns)."""
    for _ in steps(d, data, names):
        pass


def refresh_containers(d):
    """End of an AI turn: rebuild the storeys' and site's merged shapes once (importers and exporters read them)."""
    t = time.time()
    cs = [o for o in d.Objects if is_container(o)]
    for o in cs:
        o.touch()
    if cs:
        d.recompute(cs)
    return time.time() - t


# ------------------------------------------------------------------ both sides: talking over the bridge sockets
WORKER = bool(os.environ.get("AIBRIDGE_WORKER"))
# tools that act on what the person sees in their own window: they run there, after the steps before them landed
GUI_TOOLS = ("focus", "focus_area", "present", "camera", "named_view", "clip_plane", "isolate_view", "workbench",
             "select", "selection_info", "window_shot", "background", "task_panel", "perf_settings",
             "preferences", "scene", "window_status", "window_wait", "window_play",
             "stage", "replay_list")   # these two read or write the timeline folder beside the window's model
BOTH_TOOLS = ("show", "hide")
# documents are the person's: made, opened, switched, closed and saved in their window; the worker then reloads
DOC_TOOLS = ("new_doc", "open_doc", "doc_switch", "doc_close", "save_doc", "save_as")
# the timeline and the undo stack are the window's too (the worker's copy starts with no history): these move the
# window's model along them, as the person's Ctrl+Z does, then the worker takes that model again
TIMELINE_TOOLS = ("replay_goto", "replay_apply", "step_edit", "step_delete", "undo", "redo", "undo_steps")
GUI_TOOLS = GUI_TOOLS + DOC_TOOLS + TIMELINE_TOOLS
ALWAYS = ("ping", "tools", "help")
PIPE_DIR = os.path.expanduser(os.environ.get("AIBRIDGE_PIPE_DIR", "~/workarea/ai-cad/chat/pipe"))


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except Exception:
        return True


def clean_stale():
    """Step files and model copies left by FreeCAD sessions that are gone (they piled up to ~50 MB)."""
    import re, shutil
    freed = 0
    for f in os.listdir(PIPE_DIR) if os.path.isdir(PIPE_DIR) else []:
        m = re.match(r"^(?:model_)?(\d+)(?:_|\.)", f)
        if not m or _alive(int(m.group(1))):
            continue
        p = os.path.join(PIPE_DIR, f)
        try:
            if os.path.isdir(p):
                freed += sum(os.path.getsize(os.path.join(a, b)) for a, _, c in os.walk(p) for b in c)
                shutil.rmtree(p)
            else:
                freed += os.path.getsize(p)
                os.remove(p)
        except OSError:
            pass
    return freed


def rpc(port, tool, args=None, timeout=60):
    import json, socket
    s = socket.create_connection(("127.0.0.1", port), timeout=min(5, timeout))
    try:
        s.settimeout(timeout)
        s.sendall((json.dumps({"id": 1, "tool": tool, "args": args or {}}) + "\n").encode())
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(1 << 16)
            if not chunk:
                break
            buf += chunk
        return json.loads(buf.decode() or "{}").get("result", {})
    finally:
        s.close()


# ------------------------------------------------------------------ worker side
_seq = [0]
_sent = []          # (seq, tool) of the steps handed to the window, newest last
OPENED = [False]
_HELD = [0]         # the window's hand-overs and holds, counted: only the newest hand-over is opened
OPEN_ERR = [None]   # why the worker holds no model (the hand-over failed, or the person closed the model)
LOST = [None]       # steps the window did not keep: said once, on the AI's next call


def _fail(req, code, error, hint):
    return {"id": req.get("id"), "result": {"ok": False, "code": code, "error": error, "hint": hint}}


def worker_call(req, run):
    """In the worker: run one bridge request; one that changed the model is packed and handed to the window."""
    from . import registry
    tool = req.get("tool") if isinstance(req, dict) else None
    if tool in ALWAYS:
        return run(req)
    if tool not in DOC_TOOLS:      # a document tool runs in the window: it is the way out of a worker with no model
        if OPEN_ERR[0]:
            return _fail(req, "no_model", OPEN_ERR[0], "open_doc or new_doc gives the AI workspace a model again")
        if not OPENED[0]:
            return _fail(req, "starting", "the AI workspace is still opening the model",
                         "it answers in a few seconds; fcad waits and asks again by itself")
    if LOST[0]:
        msg, LOST[0] = LOST[0], None
        return _fail(req, "out_of_step", msg, "the model is as it was before those steps: look (state), then run "
                     "them again")
    if tool == "window_wait":
        return {"id": req.get("id"), "result": _wait_window(float((req.get("args") or {}).get("timeout", 120)))}
    if tool in BOTH_TOOLS:   # visibility: the AI's copy (for its pictures) and the person's window both change
        out = run(req)
        if (out.get("result") or {}).get("ok", True):
            _wait_window(120)
            try:
                rpc(int(os.environ["AIBRIDGE_GUI_PORT"]), "_pipe_gui", {"tool": tool, "args": req.get("args") or {}},
                    timeout=120)
            except Exception as e:
                FreeCAD.Console.PrintWarning("pipeline: %s did not reach the window: %s\n" % (tool, e))
        return out
    if tool == "blender_live":   # exported here (the window never pauses); only the camera comes from the window
        a = dict(req.get("args") or {})
        if not a.get("cam") and str(a.get("view", "current")) != "camera" and not a.get("close"):
            _wait_window(120)
            try:
                c = rpc(int(os.environ["AIBRIDGE_GUI_PORT"]), "_pipe_cam", {"view": a.get("view", "current"),
                                                                        "room": a.get("room")}, timeout=30)
                if c.get("ok"):
                    a["cam"] = json.dumps(c["cam"])
            except Exception:
                pass
        return run(dict(req, args=a))
    if tool in GUI_TOOLS:
        a = req.get("args") or {}
        if tool != "window_status" and not (tool == "window_play" and not int(a.get("wait", 0) or 0)):
            _wait_window(120)      # a view action must see the steps before it; the window answers between frames
        try:
            res = rpc(int(os.environ["AIBRIDGE_GUI_PORT"]), "_pipe_gui", {"tool": tool, "args": req.get("args") or {}},
                      timeout=600)
        except Exception as e:
            return {"id": req.get("id"), "result": {"ok": False, "error": "the window did not answer: %s" % e}}
        if tool in TIMELINE_TOOLS:
            OPENED[0] = False      # the window's model moved, even when the tool stopped half-way
        elif tool in DOC_TOOLS and res.get("ok") and tool not in ("save_doc", "save_as"):
            if res.get("active_model", True):
                OPENED[0], OPEN_ERR[0] = False, None   # the window sends its new model next; calls wait for it
            else:
                for n in list(FreeCAD.listDocuments()):   # no model left in the window: none here either
                    FreeCAD.closeDocument(n)
                OPENED[0], OPEN_ERR[0] = True, None
        return {"id": req.get("id"), "result": res}
    ro = not registry.TOOLS.get(tool, {}).get("mutates")
    d = FreeCAD.ActiveDocument
    w = Watch(d, net=ro) if d is not None else None
    try:
        out = run(req)
    finally:
        if w is not None:
            w.stop()
    res = out.get("result") or {}
    if w is not None and FreeCAD.ActiveDocument is d and (ro or res.get("ok", True)) and not w.empty():
        sent = res
        if ro:   # nothing rolls a read-only tool back: its change travels, so window and worker stay the same
            new, _, changed, deleted = w.split()
            res["model_changed"] = "%s is a read-only tool but changed the model (%s); the change was kept as a step" % (
                tool, ", ".join((new + changed + deleted)[:6]))
            out["result"] = res
            sent = {"ok": True, "summary": res["model_changed"]}
        _seq[0] += 1
        _sent.append((_seq[0], tool))
        del _sent[:-500]
        private_dir(PIPE_DIR)
        path = os.path.join(PIPE_DIR, "%s_%06d.pkl" % (os.getpid(), _seq[0]))
        pack(d, w, path, {"tool": tool, "args": req.get("args") or {}, "result": sent, "seq": _seq[0]})
        try:
            rpc(int(os.environ["AIBRIDGE_GUI_PORT"]), "_pipe_step", {"path": path}, timeout=30)
        except Exception as e:
            FreeCAD.Console.PrintWarning("pipeline: the window did not take step %d: %s\n" % (_seq[0], e))
        if _seq[0] % AUTOSAVE_EVERY == 0:
            autosave(d)
    return out


AUTOSAVE_EVERY = 20
AUTOSAVE_DIR = os.path.expanduser(os.environ.get("AIBRIDGE_AUTOSAVE_DIR", "~/workarea/ai-cad/houses/autosave"))


def autosave(d=None):
    """Worker: the AI's copy is the most complete one; keep it on disk (0.4 s, in the hidden process) so closing
    or losing the window never loses the AI's work."""
    d = d or FreeCAD.ActiveDocument
    if d is None:
        return None
    try:
        os.makedirs(AUTOSAVE_DIR, exist_ok=True)
        name = (os.environ.get("AIBRIDGE_DOC_LABEL") or d.Label or d.Name).replace("/", "_")
        path = os.path.join(AUTOSAVE_DIR, "%s.FCStd" % name)
        d.saveCopy(path)
        return path
    except Exception as e:
        FreeCAD.Console.PrintWarning("pipeline: autosave failed: %s\n" % e)
        return None


def _wait_window(timeout):
    """Worker: wait here (never inside the window, which may be mid-animation) until the window has every step."""
    import time
    port = int(os.environ["AIBRIDGE_GUI_PORT"])
    t0 = time.time()
    s = {}
    while time.time() - t0 < timeout:
        try:
            s = rpc(port, "window_status", timeout=10)
        except Exception as e:
            return {"ok": False, "error": "the window did not answer: %s" % e}
        if s.get("ok", True) is False:          # e.g. the window is replaying steps: ask again
            time.sleep(0.3)
            continue
        if not s.get("steps_waiting"):
            s["summary"] = "the window shows all %s step(s) (waited %.1f s)" % (s.get("last_step"), time.time() - t0)
            return s
        time.sleep(0.3)
    s.update(ok=False, error="%s step(s) still landing after %s s" % (s.get("steps_waiting"), timeout),
             hint="wait again or carry on")
    return s


def worker_open(path, have=None, why=None):
    """Worker: start over from the window's model (a copy written by the window). Answers at once and opens on the
    next event-loop turn, so the window never waits on it; tool calls meanwhile get 'starting' and retry."""
    from PySide import QtCore
    OPENED[0], OPEN_ERR[0] = False, None
    lost = [x for x in _sent if have is not None and x[0] > int(have)]
    if lost:    # steps the copy does not hold: the AI is told on its next call
        LOST[0] = "%d step(s) did not reach the person's window and are not in the model any more: %s (%s)" % (
            len(lost), ", ".join("%d %s" % x for x in lost[:12]), why or "the window's model was taken again")
    _HELD[0] += 1
    QtCore.QTimer.singleShot(0, lambda n=_HELD[0]: _open_now(path, n))
    return {"ok": True, "seq": _seq[0]}


def _open_now(path, n):
    if n != _HELD[0]:      # the window said hold, or sent another copy, after this one: that copy is out of date
        return
    try:
        for n in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(n)
        FreeCAD.openDocument(path)
        _activate_3d()
    except Exception as e:
        OPEN_ERR[0] = "the AI workspace could not open the model: %s" % e
        note(OPEN_ERR[0])
        return
    OPENED[0] = True


def _activate_3d(doc=None):
    """The 3D view of doc (default the active model) in front; never another model's tab."""
    import FreeCADGui
    from PySide import QtWidgets
    FreeCADGui.updateGui()
    mdi = FreeCADGui.getMainWindow().findChild(QtWidgets.QMdiArea)
    d = doc or FreeCAD.ActiveDocument
    views = [sw for sw in (mdi.subWindowList() if mdi is not None else [])
             if "View3DInventor" in sw.widget().metaObject().className()]
    if not views:
        return
    mine = [sw for sw in views if d is not None and sw.windowTitle().split(" : ")[0].rstrip("[*]") in (d.Label, d.Name)]
    target = (mine or views)[0]
    if mdi.activeSubWindow() is not target:
        mdi.setActiveSubWindow(target)


def worker_boot():
    """Worker start-up: no window, no Dock icon; leave when the window's FreeCAD is gone."""
    import ctypes, ctypes.util
    import FreeCADGui
    from PySide import QtCore
    FreeCADGui.getMainWindow().hide()
    try:
        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.objc_msgSend.restype = ctypes.c_void_p
        objc.objc_msgSend.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        app = objc.objc_msgSend(objc.objc_getClass(b"NSApplication"), objc.sel_registerName(b"sharedApplication"))
        f = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long)(("objc_msgSend", objc))
        f(app, objc.sel_registerName(b"setActivationPolicy:"), 1)   # accessory: no Dock icon, never in front
    except Exception as e:
        FreeCAD.Console.PrintLog("pipeline: accessory mode failed: %s\n" % e)
    parent = int(os.environ.get("AIBRIDGE_GUI_PID", "0"))

    def check():
        if parent and not _alive(parent):
            autosave()            # the window is gone: keep the AI's copy before leaving
            os._exit(0)
    t = QtCore.QTimer()
    t.setInterval(5000)        # the worker only exists while the AI works; a 5 s check costs nothing that matters
    t.timeout.connect(check)
    t.start()
    worker_boot.timer = t


# ------------------------------------------------------------------ window side
def _in_sheet(o, depth=8):
    """Inside a drawing sheet's folder (a group with AISheetTitle) — those are read on their page tab, not in 3D.
    Only folder membership counts: a sheet that merely draws a wall refers to it, and the wall stays visible."""
    x = o
    for _ in range(depth):
        if "AISheetTitle" in x.PropertiesList:
            return True
        parents = [p for p in x.InList if x in (getattr(p, "Group", None) or [])]
        if not parents:
            return False
        x = parents[0]
    return False


def hide_sheets(d, names):
    """The window shows the building in 3D; drawing sheets stay on their page tabs (the AI's copy keeps them
    visible so it can inspect them)."""
    for n in names:
        o = d.getObject(n)
        vo = getattr(o, "ViewObject", None) if o is not None else None
        if vo is not None and vo.Visibility and _in_sheet(o):
            vo.Visibility = False


def _subwindows():
    try:
        import FreeCADGui
        from PySide import QtWidgets
        mdi = FreeCADGui.getMainWindow().findChild(QtWidgets.QMdiArea)
        return set(id(w) for w in mdi.subWindowList()) if mdi is not None else set()
    except Exception:
        return set()


HELPERS = ("snapTracker", "lineTracker", "radiusTracker", "archDimTracker", "gridTracker", "wireTracker",
           "rectangleTracker", "ghostTracker", "arcTracker", "boxTracker", "planeTracker", "bsplineTracker",
           "bezcurveTracker", "polygonTracker", "dimTracker")


def hide_draft_helpers(grid=True):
    """Snap markers, guide lines and the grid that a Draft command leaves showing after it is gone: hidden when no
    command is running (the grid stays when the person turned 'always show grid' on, or with grid=False)."""
    try:
        import FreeCADGui
        from pivy import coin
        # (draftToolBar.isTaskOn is not asked: it stays True after a command's panel is closed from outside)
        if FreeCADGui.Control.activeDialog() or getattr(getattr(FreeCADGui, "Snapper", None), "running", False):
            return 0   # a Draft command is in use: its markers are live
        keep_grid = not grid or FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft").GetBool(
            "alwaysShowGrid", False)
        n = 0
        for gd in [FreeCADGui.getDocument(k) for k in FreeCAD.listDocuments()]:
            for v in gd.mdiViewsOfType("Gui::View3DInventor") if gd is not None else []:
                sg = v.getSceneGraph()
                for i in range(sg.getNumChildren()):
                    c = sg.getChild(i)
                    nm = c.getName().getString()
                    if nm in HELPERS and c.isOfType(coin.SoSwitch.getClassTypeId()) and \
                            c.whichChild.getValue() != -1 and not (keep_grid and nm == "gridTracker"):
                        c.whichChild = -1
                        n += 1
        return n
    except Exception as e:
        FreeCAD.Console.PrintLog("pipeline: draft helpers: %s\n" % e)
        return 0


def _close_new_pages(before):
    """TechDraw opens a tab for every page it is given: AI sheets stay in the tree for the person to open; the 3D
    view stays in front."""
    try:
        import FreeCADGui
        from PySide import QtWidgets
        mdi = FreeCADGui.getMainWindow().findChild(QtWidgets.QMdiArea)
        if mdi is None:
            return
        closed = False
        for sw in mdi.subWindowList():
            if id(sw) not in before and "MDIViewPage" in sw.widget().metaObject().className():
                sw.close()
                closed = True
        if closed:
            _activate_3d()
    except Exception as e:
        FreeCAD.Console.PrintLog("pipeline: page tabs: %s\n" % e)


_BANNER = [None]


def banner(text):
    """One line over the 3D view saying what the AI is doing; None removes it."""
    try:
        import FreeCADGui
        from PySide import QtCore, QtWidgets
        mw = FreeCADGui.getMainWindow()
        mdi = mw.findChild(QtWidgets.QMdiArea)
        if mdi is None:
            return
        lab = _BANNER[0]
        if text is None:
            if lab is not None:
                lab.hide()
            return
        if lab is None or lab.parent() is not mdi:
            lab = QtWidgets.QLabel(mdi)
            lab.setStyleSheet("QLabel { background: rgba(255,255,255,235); color: #1a1a1a; border: 1px solid #b8b8b8;"
                              " border-radius: 4px; padding: 5px 10px; font-size: 13px; }")
            lab.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
            _BANNER[0] = lab
        lab.setText(text)
        lab.adjustSize()
        lab.setMaximumWidth(max(300, mdi.width() - 220))
        lab.move(12, 10)
        lab.show()
        lab.raise_()
    except Exception as e:
        FreeCAD.Console.PrintLog("pipeline: banner: %s\n" % e)


def _safe_copy(replay, src, path, asked=0):
    import time
    t0 = time.time()
    while time.time() - t0 < 120 and not (os.path.exists(path) and os.path.getmtime(path) >= asked - 1):
        time.sleep(0.5)   # the worker writes this turn's autosave first
    try:
        replay.copy_to(None, path, src)
    except Exception as e:
        FreeCAD.Console.PrintLog("pipeline: history copy: %s\n" % e)


def note(msg, err=True):
    """One dated line in pipe/pipeline.log (and the report view): worker exits and dropped steps leave a trace."""
    (FreeCAD.Console.PrintError if err else FreeCAD.Console.PrintLog)("pipeline: %s\n" % msg)
    try:
        with open(os.path.join(PIPE_DIR, "pipeline.log"), "a") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def _log_tail(path, n=12):
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - 4000))
            return " | ".join(x for x in f.read().decode("utf-8", "replace").splitlines()[-n:] if x.strip())
    except Exception:
        return ""


WORKER_MAX_GB = 2.5   # the AI's hidden copy is started afresh between turns once it holds more than this ...
WORKER_GROWTH = 1.5   # ... and has grown this much over its smallest size (a big model alone is no reason)


def worker_too_big(gb, low, limit=None):
    limit = limit or FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/AIBridge").GetFloat("WorkerMaxGB", 0) \
        or WORKER_MAX_GB
    return bool(low) and gb > limit and gb > WORKER_GROWTH * low


class Pipeline:
    """The window's end: starts the worker, keeps it in step with the model, unpacks its steps between frames."""

    def __init__(self):
        self.proc = None
        self.port = None
        self.doc = None              # the window's document the worker mirrors
        self.stale = True            # the person changed the model since the worker last copied it
        self.queue = []
        self.names = {}
        self.applying = False
        self.pumping = False         # inside a step, redrawing: what changes the model now is the person, not the step
        self.undone = False          # ... and they used undo or redo: the step cannot be finished
        self.mirrored = False        # serving show/hide the worker already did on its copy: not a change of the model
        self.ready, self.want, self._poll = False, None, None
        self.have = 0                # number of the worker's last step that landed here
        self.floor = 0               # steps up to this number were made before the worker last took this model
        self.broken = None           # a step could not land: nothing lands until the worker has this model again
        self._opening, self._open_fails, self._outbox = None, 0, None
        self._w_low, self._dead = None, False
        self._obs = None
        self._timer = None

    # -- worker lifetime
    def running(self):
        return self.proc is not None and self.proc.poll() is None and self.port is not None

    def start(self):
        """Spawn the worker if it isn't running; returns at once (it takes a few seconds to come up)."""
        if self.proc is not None and self.proc.poll() is None:
            return True
        import subprocess, shutil, socket
        exe = os.path.join(FreeCAD.getHomePath(), "bin", "freecad")
        sk = socket.socket()
        sk.bind(("127.0.0.1", 0))
        port = sk.getsockname()[1]
        sk.close()
        private_dir(PIPE_DIR)
        try:
            clean_stale()
        except Exception:
            pass
        cfg = os.path.join(PIPE_DIR, "worker_user.cfg")
        try:
            shutil.copy(FreeCAD.ConfigGet("UserParameter"), cfg)   # same units and preferences; its writes stay here
        except Exception:
            pass
        env = dict(os.environ)
        for k in ("PYTHONHOME", "PYTHONPATH"):
            env.pop(k, None)
        env.update(AIBRIDGE_WORKER="1", AIBRIDGE_PORT=str(port), AIBRIDGE_GUI_PORT=os.environ.get("AIBRIDGE_PORT", "47800"),
                   AIBRIDGE_GUI_PID=str(os.getpid()), OMP_NUM_THREADS="2")
        boot = os.path.join(os.path.dirname(os.path.abspath(__file__)), "worker_boot.py")
        wlog = os.path.join(PIPE_DIR, "worker.log")
        try:
            if os.path.exists(wlog):
                os.replace(wlog, wlog + ".1")   # the log of a worker that died is the only trace of why
        except OSError:
            pass
        with open(os.open(wlog, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as log:
            self.proc = subprocess.Popen([exe, "-u", cfg, boot], env=env, stdout=log, stderr=subprocess.STDOUT)
        self.port, self.ready, self.doc, self._w_low, self._dead = port, False, None, None, False
        self.have, self.floor, self.broken, self._opening = 0, 0, None, None
        return True

    def _worker_check(self):
        """During a turn: a worker that exits says so (it used to stop a run with nothing logged)."""
        if self.proc is None or self._dead or self.proc.poll() is None:
            return
        self._dead = True
        self.ready, self.stale = False, True
        note("the AI workspace stopped (exit %s) during a turn; it starts again on the next message. Last lines: %s"
             % (self.proc.returncode, _log_tail(os.path.join(PIPE_DIR, "worker.log"))))
        banner("AI  ·  the AI workspace stopped; send the message again to restart it")

    def _trim_worker(self):
        """Between turns: a worker grown far past its own start size is replaced (the window's model is the truth)."""
        if not (self.running() and self.ready) or self.queue or self.applying or self._opening is not None:
            return
        from . import resources
        gb = resources._rss_gb([self.proc.pid])
        if not gb:
            return
        self._w_low = min(self._w_low or gb, gb)
        if not worker_too_big(gb, self._w_low):
            return
        note("the AI workspace held %.1f GB (%.1f GB at its smallest): starting a fresh one" % (gb, self._w_low), False)
        old, port = self.proc, self.port
        self.proc, self.port, self.stale, self.ready, self.doc = None, None, True, False, None

        def leave():   # off the GUI thread: the old one saves its copy and goes
            try:
                rpc(port, "_pipe_quit", timeout=30)
                old.wait(30)
            except Exception:
                old.kill()
        import threading
        threading.Thread(target=leave, daemon=True).start()

    def meter_start(self):
        """While the AI works (and only then) note the window's longest pause: the proof it stays responsive."""
        import time
        from PySide import QtCore
        if getattr(self, "_meter", None) is None:
            self._meter = QtCore.QTimer()
            self._meter.setInterval(16)
            self._meter.timeout.connect(self._meter_tick)
        self._m_last, self._m_max, self._m_slow, self._m_t0 = time.time(), 0.0, 0, time.time()
        self._meter.start()
        if getattr(self, "_guard", None) is None:
            self._guard = QtCore.QTimer()
            self._guard.setInterval(2000)
            self._guard.timeout.connect(self._worker_check)
        self._guard.start()   # only while the AI works

    def _meter_tick(self):
        import time
        now = time.time()
        g = now - self._m_last
        self._m_last = now
        self._m_max = max(self._m_max, g)
        self._m_slow += g > 0.2

    def meter_stop(self):
        import time
        if getattr(self, "_guard", None) is not None:
            self._guard.stop()
        if getattr(self, "_meter", None) is None or not self._meter.isActive():
            return
        self._meter.stop()
        self.last_meter = {"seconds": round(time.time() - self._m_t0, 1), "longest_pause": round(self._m_max, 3),
                           "pauses_over_0.2s": self._m_slow}
        try:
            with open(os.path.join(PIPE_DIR, "meter.log"), "a") as f:
                f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), self.last_meter))
        except Exception:
            pass

    def begin(self, d):
        """An AI turn starts on document d: the AI talks to the worker's port from now on. Nothing here waits:
        the worker gets the model as soon as it answers (the AI's first calls retry until then)."""
        self.turn_done = False
        self.meter_start()
        self._resources()
        try:
            self._trim_worker()
        except Exception as e:
            FreeCAD.Console.PrintLog("pipeline: worker size check: %s\n" % e)
        if not self.start():
            return None
        self.want, self._open_fails = d.Name, 0
        if self.in_step(d):
            return self.port
        if self.ready and self._opening is None:
            self._tell("_pipe_hold")   # until it has this model the worker answers 'starting': no call on the old one
        self._poll_start()             # runs only until the worker holds the model, then stops
        return self.port

    def prepare(self, d, then):
        """Have the worker hold model d (start it if needed), then call then() on the main thread."""
        from PySide import QtCore
        if not self.start():
            return False
        self.want, self._open_fails = d.Name, 0
        if not self.in_step(d):
            self._poll_start()
        t = QtCore.QTimer()
        t.setInterval(300)
        me = self

        def check():
            if me.in_step(d):
                t.stop()
                then()
        t.timeout.connect(check)
        t.start()
        self._prep_timer = t   # kept alive
        return True

    def in_step(self, d):
        """The worker holds this model as it is now."""
        return self.ready and self.doc == d.Name and not self.stale and self._opening is None

    def _poll_start(self):
        if self._poll is None:
            from PySide import QtCore
            self._poll = QtCore.QTimer()
            self._poll.setInterval(300)
            self._poll.timeout.connect(self._try_sync)
        self._poll.start()

    def _tell(self, tool, args=None, box=None):
        """Send the worker a request off the window's thread (it may be busy for a long time), in the order asked;
        the answer, or the error, is left in box["res"]."""
        import queue, threading
        if self._outbox is None:
            self._outbox = out = queue.Queue()

            def run():
                while True:
                    port, t, a, b = out.get()
                    try:
                        r = rpc(port, t, a, timeout=120)
                    except Exception as e:
                        r = {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}
                    if b is not None:
                        b["res"] = r
            threading.Thread(target=run, daemon=True).start()
        self._outbox.put((self.port, tool, args or {}, box))

    def _try_sync(self):
        """Poll tick: take the worker's answer to a hand-over, or hand the wanted model over once that can be done."""
        if self.proc is None or self.proc.poll() is not None:
            self._poll.stop()
            wlog = os.path.join(PIPE_DIR, "worker.log")
            note("the AI workspace did not start (exit %s, see %s). Last lines: %s"
                 % (getattr(self.proc, "returncode", None), wlog, _log_tail(wlog)))
            return
        if not self._answer():
            return
        if not self.ready:
            try:
                self.ready = bool(rpc(self.port, "ping", timeout=0.15).get("ok"))  # busy starting: ask again later
            except Exception:
                return
            if not self.ready:
                return
        if self.want not in FreeCAD.listDocuments():
            self._poll.stop()
            return
        d = FreeCAD.getDocument(self.want)
        if self.in_step(d):
            self._poll.stop()
            return
        try:
            self.sync(d)
        except Exception as e:
            self._open_failed("%s: %s" % (type(e).__name__, e))

    def _answer(self):
        """Take the worker's answer to a hand-over if it has come; False while it is awaited or when it failed.
        Steps that arrived meanwhile were held (see _next): the answer says which of them are older than the copy."""
        box = self._opening
        if box is None:
            return True
        if box["res"] is None:
            return False
        self._opening = None
        ok = bool(box["res"].get("ok"))
        if ok:
            self.have = self.floor = int(box["res"].get("seq", self.have))
            self.broken, self._open_fails = None, 0
        else:
            self._open_failed(box["res"].get("error"))
        if self.queue and self._timer is not None:
            self._timer.start(0)
        return ok

    def _open_failed(self, why):
        self.stale = True
        self._open_fails += 1
        note("the AI workspace did not take the model (try %d of %d): %s" % (self._open_fails, OPEN_TRIES, why))
        if self._open_fails >= OPEN_TRIES:
            self._poll.stop()
            self._tell("_pipe_open", {"error": "the window could not hand its model to the AI workspace: %s" % why})
            banner("AI  ·  the AI workspace could not take the model; send the message again")

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            try:
                rpc(self.port, "_pipe_quit", timeout=3)
            except Exception:
                pass
            try:
                self.proc.wait(5)
            except Exception:
                self.proc.kill()
        self.proc, self.port, self.stale, self.ready, self.doc = None, None, True, False, None

    # -- keeping the worker's copy the same as the window's model
    def sync(self, d):
        """Give the worker this model (a copy: 0.4 s for a 2,000-object house). True when it already holds it;
        else the copy is on its way, or waits until no step is landing (the poll in _try_sync follows it up)."""
        if self.in_step(d):
            return True
        if self._opening is None and not self.queue and not self.applying:
            path = os.path.join(PIPE_DIR, "model_%d.FCStd" % os.getpid())
            d.saveCopy(path)
            # from the copy on, every change by the person counts again (the observer sets stale)
            self.doc, self.stale, self.names = d.Name, False, {}
            self._watch(d)
            self._opening = {"res": None}
            self._tell("_pipe_open", {"path": path, "label": d.Label, "have": self.have,
                                      "why": (self.broken or {}).get("why")}, self._opening)
        self._poll_start()
        return False

    def _watch(self, d):
        if self._obs is not None:
            try:
                FreeCAD.removeDocumentObserver(self._obs)
            except Exception:
                pass
        me = self

        class Obs:
            def _mark(self, o):
                if (not me.applying or me.pumping) and not me.mirrored and o.Document.Name == me.doc:
                    me.stale = True

            def slotChangedObject(self, o, prop):
                self._mark(o)

            def slotCreatedObject(self, o):
                self._mark(o)

            def slotDeletedObject(self, o):
                self._mark(o)

            def slotUndoDocument(self, doc):
                if doc.Name == me.doc and (not me.applying or me.pumping):
                    me.stale, me.undone = True, me.pumping

            def slotRedoDocument(self, doc):
                self.slotUndoDocument(doc)

            def slotStartSaveDocument(self, doc, path):
                # saving writes the storeys' merged shapes: bring them up to date first (importers read them)
                if doc.Name == me.doc:
                    cs = [o for o in doc.Objects if is_container(o) and "Touched" in o.State]
                    if cs:
                        was, me.applying = me.applying, True
                        try:
                            doc.recompute(cs)
                        finally:
                            me.applying = was
        self._obs = Obs()
        FreeCAD.addDocumentObserver(self._obs)

    # -- steps arriving from the worker
    def take(self, path):
        self.queue.append(path)
        if self._timer is None:
            from PySide import QtCore
            self._timer = QtCore.QTimer()
            self._timer.setSingleShot(True)
            self._timer.timeout.connect(self._next)
        if not self.applying and self._opening is None:
            self._timer.start(0)

    def pending(self):
        return len(self.queue) + (1 if self.applying else 0)

    def when_idle(self, fn):
        """Run fn once every step that arrived has landed (now, if none is waiting)."""
        if not self.queue and not self.applying:
            fn()
            return
        self.after_drain = getattr(self, "after_drain", []) + [fn]

    def _next(self):
        if self.applying or self._opening is not None:   # mid hand-over: _answer starts the queue again
            return
        if self.queue:
            self.run_one()
        if self.queue:
            self._timer.start(0)
        else:
            todo, self.after_drain = getattr(self, "after_drain", []), []
            for fn in todo:
                fn()
            if getattr(self, "turn_done", False):
                self.turn_done = False
                self.finish_turn()

    def end_turn(self):
        """The AI finished: the window may still be animating its last steps; refresh storeys when they land."""
        if self.running():
            import threading
            port = self.port

            def ask():
                try:
                    rpc(port, "_pipe_autosave", timeout=60)
                except Exception:
                    pass
            # the window never waits for the save: the worker may still be starting (that froze it 8.9 s once)
            self._asked = __import__("time").time()
            threading.Thread(target=ask, daemon=True).start()
        self.turn_done = True
        if not self.queue and not self.applying:
            self.turn_done = False
            self.finish_turn()

    def run_one(self):
        """Apply the oldest step: animation in, one object per event-loop turn, one undo step, one timeline step."""
        from PySide import QtCore, QtWidgets
        from . import replay, showcase
        self._answer()
        path = self.queue.pop(0)
        d = FreeCAD.getDocument(self.doc) if self.doc in FreeCAD.listDocuments() else None
        import re
        m = re.match(r"^\d+_(\d+)\.pkl$", os.path.basename(path))
        seq = int(m.group(1)) if m else None
        data, why = None, None
        if self.broken is not None or (seq is not None and seq <= self.floor):
            note("step %s dropped: it was made before the AI workspace took this model again"
                 % os.path.basename(path), False)
        else:
            try:
                data = load_step(path)
            except Exception as e:
                why = "unreadable, dropped: %s" % e
            if data is not None and d is None:
                data, why = None, "dropped: its model is closed"
            elif data is not None and seq is not None and seq != self.have + 1:
                data, why = None, "dropped: step %d never arrived" % (self.have + 1)
        if data is None:
            if why:
                self._break(seq, os.path.basename(path), why)
            try:
                os.remove(path)
            except OSError:
                pass
            replay.changed()
            return
        self.applying = True
        meta = data["meta"]
        show = None
        try:
            if FreeCAD.ActiveDocument is not d:
                FreeCAD.setActiveDocument(d.Name)
            # more than FAST_FORWARD steps behind: no animation, no thumbnails, a redraw every ~0.1 s - the window
            # jumps to where the AI is; every step still lands on the timeline, to be played back any time
            fast = len(self.queue) >= FAST_FORWARD or getattr(self, "catching_up", False)
            self.catching_up = fast and bool(self.queue)
            show = None if fast else showcase.before(meta["tool"], meta.get("args") or {})
            if d.UndoMode == 0:
                d.UndoMode = 1          # each AI step must stay undoable: the Steps timeline walks undo/redo
            tabs0 = _subwindows()
            before = replay.undo_before(d)
            d.openTransaction("AI: " + meta["tool"])
            try:
                last = time.time()
                self.undone = False
                for _ in steps(d, data, self.names):
                    if time.time() - last >= SLICE_S[fast]:     # redraw between batches, not after every object
                        self.pumping = True       # what happens in here is the person's doing (see _watch)
                        try:
                            QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 15)
                        finally:
                            self.pumping = False
                        if self.undone:
                            raise RuntimeError("undo or redo was used while the step was landing")
                        last = time.time()
                d.commitTransaction()
            except Exception as e:
                d.abortTransaction()
                self._break(seq, meta["tool"], "not applied: %s" % e)
                showcase.cancel(show)
                hide_draft_helpers()
                return
            if seq is not None:
                self.have = seq
            hide_sheets(d, [self.names.get(n, n) for n in data["order"]])
            _close_new_pages(tabs0)
            hide_draft_helpers()
            if d is not None:
                attach_containers(d)
            replay.NO_THUMB[0] = fast
            try:
                rec = replay.record(meta["tool"], meta.get("args") or {}, meta.get("result") or {}, True, before, d)
            finally:
                replay.NO_THUMB[0] = WORKER
            what = ((meta.get("result") or {}).get("summary") or meta["tool"]).split(". ")[0][:110]
            left = len(self.queue)
            if fast and left:
                banner("AI  ·  catching up: %d step(s) to go  (all of them stay on the Steps timeline)" % left)
            else:
                banner("AI  ·  step %s:  %s" % (rec["n"] if rec else "", what))
            if show:
                showcase.after(show, meta.get("result") or {})
            if not (fast and self.queue):       # a live Blender view follows once the window has caught up
                try:
                    from .tools import render as _render
                    _render.live_update()
                except Exception:
                    pass
        finally:
            self.applying = False
            try:
                os.remove(path)
            except OSError:
                pass
            replay.changed()

    def _break(self, seq, tool, why):
        """A step cannot land: none after it may land on a model that lacks it. The worker takes this model again
        (the poll hands it over) and tells the AI which steps are gone; without a model it is told that."""
        self.broken = {"seq": seq, "tool": tool, "why": why}
        self.stale = True
        note("step %s (%s) %s; the steps after it wait until the AI workspace has this model again" % (seq, tool, why))
        banner("AI  ·  a step could not be shown here; the AI is told and does it again")
        if self.doc in FreeCAD.listDocuments():
            self.want = self.doc
            if self.port is not None:
                self._tell("_pipe_hold")   # now, not on the poll: the worker's copy still holds the dropped work
            self._poll_start()
        elif self.port is not None:
            self._tell("_pipe_open", {"error": "the model the AI was working on was closed in the window"})

    def flush(self):
        """Apply everything that arrived (before a tool that acts on the window, or at the end of a turn)."""
        while self.queue and not self.applying and self._opening is None:
            self.run_one()

    def finish_turn(self):
        """The AI is done and its steps have landed. Storey and site merged shapes are not rebuilt here (that paused
        the window 0.4-0.8 s per storey, and nothing draws them; the AI's tools read the worker's): they are
        refreshed when the model is saved (see _watch)."""
        self.flush()
        self.meter_stop()
        banner(None)
        hide_draft_helpers()
        self._history_to_autosave()
        self._resources()

    def _resources(self):
        try:
            from . import resources
            resources.check_later(self.proc.pid if self.proc is not None and self.proc.poll() is None else None)
        except Exception as e:
            FreeCAD.Console.PrintLog("pipeline: resources: %s\n" % e)

    def _history_to_autosave(self):
        """The worker saved the AI's copy; once every step has landed here, the timeline goes beside it."""
        try:
            from . import replay
            if self.doc not in FreeCAD.listDocuments():
                return
            d = FreeCAD.getDocument(self.doc)
            path = os.path.join(AUTOSAVE_DIR, "%s.FCStd" % (d.Label or d.Name).replace("/", "_"))
            src = replay.replay_dir(d)
            asked = getattr(self, "_asked", 0)
            if os.path.isdir(src) and asked:
                import threading
                threading.Thread(target=lambda: _safe_copy(replay, src, path, asked), daemon=True).start()
        except Exception as e:
            FreeCAD.Console.PrintLog("pipeline: history not copied to autosave: %s\n" % e)

PIPE = Pipeline() if not WORKER else None


def gui_request(tool, args):
    """In the window: answer the worker's internal requests."""
    if tool == "_pipe_step":
        import re
        name = os.path.basename(str(args.get("path", "")))
        if not re.match(r"^\d+_\d+\.pkl$", name):
            return {"ok": False, "error": "not a step file of this session: %r" % name}
        PIPE.take(os.path.join(PIPE_DIR, name))
        return {"ok": True, "queued": PIPE.pending()}
    if tool == "_pipe_cam":
        from .tools import render
        return {"ok": True, "cam": render._camera(render._check_view(args.get("view") or "current"), args.get("room"))}
    if tool == "_pipe_gui":
        from . import server
        name = args["tool"]          # the worker waited for the window before sending it (see _wait_window)
        PIPE.mirrored = name in BOTH_TOOLS   # else every show/hide cost a whole model copy on the next turn
        try:
            res = server.dispatch({"id": 0, "tool": name, "args": args.get("args") or {}})["result"]
        finally:
            PIPE.mirrored = False
        moved = name in TIMELINE_TOOLS or (name in DOC_TOOLS and res.get("ok") and name not in ("save_doc", "save_as"))
        if moved:      # the worker waits ('starting') for the model the window has now; the poll hands it over
            d = FreeCAD.ActiveDocument
            PIPE.stale = True
            if name in DOC_TOOLS:
                res = dict(res, active_model=d.Name if d is not None else None)
            if d is not None:
                PIPE.want, PIPE._open_fails = d.Name, 0
                PIPE._poll_start()
        return res
    return {"ok": False, "error": "unknown pipeline request %s" % tool}


def worker_request(tool, args):
    """In the worker: requests from the window."""
    if tool == "_pipe_open":
        if args.get("error"):      # the window has no model to give: say why instead of 'starting' for ever
            _HELD[0] += 1
            OPENED[0], OPEN_ERR[0] = False, str(args["error"])
            return {"ok": True, "seq": _seq[0]}
        if args.get("label"):
            os.environ["AIBRIDGE_DOC_LABEL"] = args["label"]
        return worker_open(args["path"], args.get("have"), args.get("why"))
    if tool == "_pipe_hold":       # the copy here is not the window's model any more: no call may run on it
        _HELD[0] += 1
        OPENED[0] = False
        return {"ok": True}
    if tool == "_pipe_quit":
        from PySide import QtCore
        autosave()
        QtCore.QTimer.singleShot(100, lambda: os._exit(0))
        return {"ok": True}
    if tool == "_pipe_autosave":
        p = autosave()
        return {"ok": bool(p), "path": p}
    return {"ok": False, "error": "unknown pipeline request %s" % tool}
