"""Seeing the inside of a building: a dollhouse cut (roof and ceilings off, walls cut at chest height) and a walk-in
camera (drag looks around, wheel widens the view, W/S walk, walls stop you, Esc leaves). View only: the model is untouched."""
import math

import FreeCAD

EYE = 1600.0
_state = {}  # document name -> {"clip": node, "sg": scene graph, "hidden": [names]}


def _view():
    import FreeCADGui as Gui
    gd = Gui.ActiveDocument
    v = gd.ActiveView if gd is not None else None
    return v if v is not None and hasattr(v, "getSceneGraph") else None


def covers(o):
    """Things above the rooms that hide them: roofs and ceilings."""
    import Draft
    return Draft.getType(o) == "Roof" or ("AIFinishPart" in o.PropertiesList and o.AIFinishPart == "ceiling")


def floor_z(d):
    import Draft
    zs = [o.Shape.BoundBox.ZMin for o in d.Objects if Draft.getType(o) == "Wall" and not o.Shape.isNull()]
    return min(zs) if zs else 0.0


def dollhouse(on=True, cut=None, d=None, v=None):
    """Roof and ceilings hidden and every wall cut at `cut` above the floor, so all rooms show from above."""
    if _walk is not None and (d is None or d is _walk.d):
        sync_button()
        return None   # walking inside: the walls stay whole until the person leaves
    try:
        return _dollhouse(on, cut, d, v)
    finally:
        sync_button()


def sync_button(*_a):
    """The Dollhouse button shows whether the active model is cut, whoever turned it on (the AI, voice, walk)."""
    try:
        import FreeCADGui
        from PySide import QtWidgets
        tb = FreeCADGui.getMainWindow().findChild(QtWidgets.QToolBar, "AIViewBar")
        act = next((a for a in tb.actions() if a.text() == "Dollhouse"), None) if tb is not None else None
        if act is not None:
            on = is_dollhouse()
            if act.isChecked() != on:
                act.blockSignals(True)
                act.setChecked(on)
                act.blockSignals(False)
    except Exception:
        pass


def _dollhouse(on, cut, d, v):
    d = d or FreeCAD.ActiveDocument
    v = v or _view()
    if d is None or v is None:
        return False
    st = _state.get(d.Name)
    if st:
        try:
            st["sg"].removeChild(st["clip"])
        except Exception:
            pass
        for n, sw, mode in st["hidden"]:
            try:
                sw.whichChild.setValue(mode)
            except Exception:
                pass
        _state.pop(d.Name, None)
    if not on:
        return False
    from pivy import coin
    z = floor_z(d) + (cut if cut is not None else 1900.0)
    hidden = []
    import FreeCADGui
    gd_mod = FreeCADGui.getDocument(d.Name).Modified
    for o in d.Objects:
        vo = getattr(o, "ViewObject", None)
        if vo is not None and covers(o):
            sw = _switch(vo)
            if sw is not None:
                # view only: Visibility is saved with the file, so a model saved in this view would lose its roof
                hidden.append((o.Name, sw, sw.whichChild.getValue()))
                sw.whichChild.setValue(-1)
    sg = v.getSceneGraph()
    clip = coin.SoClipPlane()
    clip.plane.setValue(coin.SbPlane(coin.SbVec3f(0, 0, -1), -z))
    sg.insertChild(clip, 0)
    _state[d.Name] = {"clip": clip, "sg": sg, "hidden": hidden, "z": z}
    FreeCADGui.getDocument(d.Name).Modified = gd_mod
    return True


def suspend(d):
    """Take the cut off for a moment (an outside picture); returns a callable that puts it back."""
    st = _state.get(d.Name) if d is not None else None
    if not st:
        return lambda: None
    cut = st["z"] - floor_z(d)
    dollhouse(False, d=d)
    return lambda: dollhouse(True, cut=cut, d=d)


def _switch(vo):
    from pivy import coin
    root = vo.RootNode
    for i in range(root.getNumChildren()):
        ch = root.getChild(i)
        if ch.isOfType(coin.SoSwitch.getClassTypeId()):
            return ch
    return None


def is_dollhouse(d=None):
    d = d or FreeCAD.ActiveDocument
    return d is not None and d.Name in _state


# ------------------------------------------------------------------ walk-in camera
def place_inside(v, d, room=None):
    """Perspective camera at eye height in a room's corner, looking across it. Returns (pos, yaw, pitch)."""
    from .tools import finish
    rs = finish.rooms(d)
    if not rs:
        bb = FreeCAD.BoundBox()
        for o in d.Objects:
            if getattr(o, "Shape", None) is not None and not o.Shape.isNull():
                bb.add(o.Shape.BoundBox)
        pts = [FreeCAD.Vector(bb.XMin, bb.YMin, 0), FreeCAD.Vector(bb.XMax, bb.YMax, 0)]
        z = bb.ZMin if bb.isValid() else 0.0
    else:
        if room is None:
            import Part
            room = max(rs, key=lambda k: Part.Face(Part.makePolygon(rs[k][0] + [rs[k][0][0]])).Area)
        name, (pts, z, _h) = finish._room(d, room)
    xs, ys = [p.x for p in pts], [p.y for p in pts]
    a = FreeCAD.Vector(min(xs), min(ys), 0)
    b = FreeCAD.Vector(max(xs), max(ys), 0)
    pos = a + (b - a) * 0.12
    pos.z = (z or 0.0) + EYE
    tgt = b - (b - a) * 0.12
    yaw = math.atan2(tgt.y - pos.y, tgt.x - pos.x)
    _aim(v, pos, yaw, -0.12)
    return pos, yaw, -0.12


def _aim(v, pos, yaw, pitch, fov=62.0):
    from pivy import coin
    if v.getCameraType() != "Perspective":
        v.setCameraType("Perspective")
    cam = v.getCameraNode()
    cam.position.setValue(pos.x, pos.y, pos.z)
    dv = FreeCAD.Vector(math.cos(yaw) * math.cos(pitch), math.sin(yaw) * math.cos(pitch), math.sin(pitch))
    t = pos + dv * 3000.0
    cam.pointAt(coin.SbVec3f(t.x, t.y, t.z), coin.SbVec3f(0, 0, 1))
    cam.heightAngle.setValue(math.radians(fov))
    cam.focalDistance.setValue(3000.0)
    cam.nearDistance.setValue(50.0)
    cam.farDistance.setValue(500000.0)  # offscreen pictures use these as given (no auto clipping)


def room_centre(d, room=None):
    """(name, eye point at the room's middle, yaw along its long side) for walking; largest room by default."""
    import Part
    from .tools import finish
    rs = finish.rooms(d)
    if not rs:
        return None, None, 0.0
    if room is None:
        room = max(rs, key=lambda k: Part.Face(Part.makePolygon(rs[k][0] + [rs[k][0][0]])).Area)
    name, (pts, z, _h) = finish._room(d, room)
    c = Part.Face(Part.makePolygon(pts + [pts[0]])).CenterOfMass
    xs, ys = [p.x for p in pts], [p.y for p in pts]
    yaw = 0.0 if (max(xs) - min(xs)) >= (max(ys) - min(ys)) else math.pi / 2
    return name, FreeCAD.Vector(c.x, c.y, (z or 0.0) + EYE), yaw


def storey_floors(d):
    """Floor levels people stand on (storeys, else room levels), lowest first."""
    zs = sorted({round(o.Placement.Base.z, 1) for o in d.Objects if getattr(o, "IfcType", "") == "Building Storey"})
    if not zs:
        from .tools import finish
        zs = sorted({round(v[1] or 0.0, 1) for v in finish.rooms(d).values()})
    return zs or [0.0]


class Walk:
    """Stand inside: drag to look around in place, wheel widens or narrows the view, W/S walk (walls stop you),
    double-click a spot to go there, L turns slowly all the way round, R/F next floor up/down, Esc leaves."""
    FOV = (35.0, 110.0)

    def __init__(self, room=None):
        from PySide import QtCore, QtWidgets
        import FreeCADGui as Gui
        self.v = _view()
        self.d = FreeCAD.ActiveDocument
        if self.v is None or self.d is None:
            raise RuntimeError("no 3D view")
        self.name = self.d.Name
        self.cam0 = self.v.getCamera()
        self.type0 = self.v.getCameraType()
        self.cut = suspend(self.d) if is_dollhouse(self.d) else None  # whole walls inside; the same cut back after
        try:   # a half-finished Draft command (its box and snap markers) would sit in front of the camera
            if Gui.Control.activeDialog():
                Gui.Control.closeDialog()
            from . import pipeline
            pipeline.hide_draft_helpers()
        except Exception:
            pass
        self.fov = 75.0
        self.drag = None
        self.spin = QtCore.QTimer()
        self.spin.setInterval(33)
        self.spin.timeout.connect(self._spin)
        self._blockers = None
        self.goto(room)
        gl = [w for w in Gui.getMainWindow().findChildren(QtWidgets.QWidget)
              if w.isVisible() and w.metaObject().className() == "QOpenGLWidget"]
        self.w = max(gl, key=lambda w: w.width() * w.height()) if gl else None
        walk = self
        if self.w is not None:
            self.w.setFocus()   # keys walk now, not type into the command line that had focus
        self.mdi = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
        self.sub = self.mdi.activeSubWindow() if self.mdi is not None else None
        if self.mdi is not None:
            self.mdi.subWindowActivated.connect(self._tab)
        E = QtCore.QEvent

        class F(QtCore.QObject):
            def eventFilter(self, obj, ev):
                t = ev.type()
                if t in (E.KeyPress, E.ShortcutOverride):
                    if ev.modifiers() & (QtCore.Qt.ControlModifier | QtCore.Qt.MetaModifier | QtCore.Qt.AltModifier):
                        return False   # Ctrl/Cmd shortcuts (save, undo) still work while walking
                    f = QtWidgets.QApplication.focusWidget()
                    if isinstance(f, (QtWidgets.QLineEdit, QtWidgets.QPlainTextEdit, QtWidgets.QTextEdit,
                                      QtWidgets.QAbstractSpinBox)) and ev.key() != QtCore.Qt.Key_Escape:
                        return False  # the person clicked into the chat or command line to type
                    if ev.key() not in walk.KEYS:
                        return False
                    if t == E.ShortcutOverride:
                        ev.accept()   # no single-key FreeCAD shortcut or command-line alias takes a walking key
                        return True
                    return walk.key(ev.key())
                if t not in (E.Wheel, E.MouseButtonPress, E.MouseButtonRelease, E.MouseMove, E.MouseButtonDblClick):
                    return False
                if walk.w is None or not (obj is walk.w or (isinstance(obj, QtWidgets.QWidget)
                                                           and walk.w.isAncestorOf(obj))):
                    return False
                return walk.mouse(t, ev)   # the 3D view's own orbit/select never sees these while walking
        self.filter = F()
        QtWidgets.QApplication.instance().installEventFilter(self.filter)
        FreeCAD.addDocumentObserver(self)
        self.hint()

    @property
    def KEYS(self):
        from PySide import QtCore
        Q = QtCore.Qt
        return (Q.Key_Escape, Q.Key_W, Q.Key_Up, Q.Key_S, Q.Key_Down, Q.Key_A, Q.Key_Left, Q.Key_D, Q.Key_Right,
                Q.Key_Q, Q.Key_E, Q.Key_R, Q.Key_F, Q.Key_L, Q.Key_Plus, Q.Key_Minus, Q.Key_Equal)

    # -- where we stand
    def goto(self, room=None):
        """Stand in the middle of a room (the largest one by default), looking along it."""
        name, pos, yaw = room_centre(self.d, room)
        self._blockers = None
        if pos is None:
            pos, yaw, _p = place_inside(self.v, self.d, room)
        else:
            from .tools import finish
            pos = self.clear_spot(pos, finish._room(self.d, name)[1][0])
        self.room, self.pos, self.yaw, self.pitch = name, pos, yaw, -0.05
        self.aim()
        self.hint()

    def aim(self):
        _aim(self.v, self.pos, self.yaw, self.pitch, self.fov)

    def blockers(self):
        """Solids a person can't walk through: walls, windows, columns, furniture, people; not floors, ceilings,
        roofs, rugs or doors (doors are holes in the walls)."""
        if self._blockers is None:
            import Draft
            import Part
            skip = ("Slab", "Roof", "Covering", "Floor", "Footing", "Door", "Stair", "Stair Flight", "Ramp")
            out = []
            for o in self.d.Objects:
                if o.TypeId in ("App::Part", "App::DocumentObjectGroup", "App::Origin") or \
                        Draft.getType(o) in ("BuildingPart", "Building", "Site", "Space") or \
                        getattr(o, "IfcType", "") in skip or "AIFinishPart" in o.PropertiesList:
                    continue
                try:
                    if not o.Visibility or (o.getParentGeoFeatureGroup() is not None and o.TypeId != "App::Link"
                                            and not o.getParentGeoFeatureGroup().Visibility):
                        continue
                    sh = Part.getShape(o)
                    if sh is None or sh.isNull() or not sh.Solids:
                        continue
                    if o.getParentGeoFeatureGroup() is not None:   # furniture parts sit in their piece's frame
                        sh = sh.copy()
                        sh.Placement = o.getGlobalPlacement()
                except Exception:
                    continue
                if sh.BoundBox.ZLength < 120:   # rugs, mats, thin finishes: walk over them
                    continue
                out.append(sh)
            self._blockers = out
        return self._blockers

    def free(self, a, b):
        """True when a person can walk the straight line a -> b (checked at knee and eye height, 250 mm ahead)."""
        import Part
        u = b - a
        if u.Length < 1e-6:
            return True
        u.normalize()
        end = b + u * 250.0
        for dz in (-EYE + 450.0, 0.0):
            seg = Part.LineSegment(a + FreeCAD.Vector(0, 0, dz), end + FreeCAD.Vector(0, 0, dz)).toShape()
            sb = seg.BoundBox
            here = a + FreeCAD.Vector(0, 0, dz)
            for s in self.blockers():
                if not s.BoundBox.intersect(sb):
                    continue
                try:
                    if s.distToShape(seg)[0] < 1.0 and not s.isInside(here, 1.0, True):
                        return False   # (standing inside something already: stepping out is allowed)
                except Exception:
                    pass
        return True

    def clear_spot(self, c, pts):
        """The free point nearest the room's middle (a bed or table often stands there), 350 mm from anything."""
        import Part
        poly = Part.Face(Part.makePolygon(pts + [pts[0]]))
        xs, ys = [p.x for p in pts], [p.y for p in pts]
        cand = []
        x = min(xs) + 300
        while x < max(xs) - 299:
            y = min(ys) + 300
            while y < max(ys) - 299:
                if poly.isInside(FreeCAD.Vector(x, y, poly.BoundBox.ZMin), 1.0, True):
                    cand.append(FreeCAD.Vector(x, y, c.z))
                y += 150
            x += 150
        cand.sort(key=lambda q: (q - c).Length)
        for q in [c] + cand[:400]:
            post = Part.LineSegment(q + FreeCAD.Vector(0, 0, -EYE + 300), q + FreeCAD.Vector(0, 0, 100)).toShape()
            pb = post.BoundBox
            pb.enlarge(350)
            if all(not s.BoundBox.intersect(pb) or s.distToShape(post)[0] > 350 for s in self.blockers()):
                return q
        return c

    def step(self, fwd, side=0.0, dist=300.0):
        dv = FreeCAD.Vector(math.cos(self.yaw), math.sin(self.yaw), 0) * fwd + \
            FreeCAD.Vector(-math.sin(self.yaw), math.cos(self.yaw), 0) * side
        to = self.pos + dv * dist
        if self.free(self.pos, to):
            self.pos = to
            self.aim()
            return True
        self._say("A wall is in the way: turn, or double-click where you want to go (through a door)")
        return False

    def walk_to(self, p):
        """Go to a clicked spot at eye height, stopping short of whatever is in the way."""
        tgt = FreeCAD.Vector(p.x, p.y, self.pos.z)
        u = tgt - self.pos
        n = int(u.Length // 200)
        if n == 0:
            return
        u.normalize()
        here = self.pos
        for _ in range(n):
            nxt = here + u * 200.0
            if not self.free(here, nxt):
                break
            here = nxt
        self.pos = here
        self.yaw = math.atan2(u.y, u.x)
        self.aim()

    def floor(self, up):
        zs = storey_floors(self.d)
        cur = self.pos.z - EYE
        nxt = [z for z in zs if (z > cur + 1 if up else z < cur - 1)]
        if nxt:
            self.pos = FreeCAD.Vector(self.pos.x, self.pos.y, (min(nxt) if up else max(nxt)) + EYE)
            self._blockers = None
            self.aim()

    # -- input
    def mouse(self, t, ev):
        from PySide import QtCore
        E, Q = QtCore.QEvent, QtCore.Qt
        self.spin.stop()
        if t == E.Wheel:
            dy = ev.angleDelta().y()
            if ev.modifiers() & Q.ShiftModifier:
                self.step(1 if dy > 0 else -1)
            else:   # wider = more of the room at once
                self.fov = max(self.FOV[0], min(self.FOV[1], self.fov + (-5.0 if dy > 0 else 5.0)))
                self.aim()
                self._say("View width %d°" % self.fov)
            return True
        p = ev.position()
        if t == E.MouseButtonDblClick and ev.button() == Q.LeftButton:
            self.drag = None
            try:
                info = self.v.getObjectInfo(self.v.getCursorPos())
            except Exception:
                info = None
            if info and "x" in info:
                self.walk_to(FreeCAD.Vector(info["x"], info["y"], info["z"]))
            return True
        if t == E.MouseButtonPress:
            self.drag = (p.x(), p.y())
            return True
        if t == E.MouseMove and self.drag is not None:
            dx, dy = p.x() - self.drag[0], p.y() - self.drag[1]
            self.drag = (p.x(), p.y())
            k = math.radians(self.fov) / max(200.0, self.w.height() if self.w is not None else 800.0)
            self.yaw += dx * k
            self.pitch = max(-1.35, min(1.35, self.pitch - dy * k))
            self.aim()
            return True
        if t == E.MouseButtonRelease:
            self.drag = None
            return True
        return False

    def _spin(self):
        self.yaw += math.radians(1.2)
        self.aim()

    def _tab(self, sw):
        if sw is not None and sw is not self.sub:
            self.stop()   # another tab: walking belongs to the model it started in

    def _say(self, text, ms=4000):
        try:
            __import__("FreeCADGui").getMainWindow().statusBar().showMessage(text, ms)
        except Exception:
            pass

    def hint(self):
        self._say("Walking%s: drag to look around, wheel = wider/narrower view, W/S walk, A/D turn, Q/E look up/down, "
                  "double-click a spot to go there, L = turn all the way round, R/F floor up/down, Esc leaves"
                  % (" in " + self.room if getattr(self, "room", None) else ""), 0)

    def alive(self):
        """The walked model is still open (a closed document's own attributes cannot be read any more)."""
        return self.d is not None and FreeCAD.listDocuments().get(self.name) is self.d

    def slotDeletedDocument(self, doc):
        if doc is self.d:
            self.d = None   # closing: nothing of its view is put back
            self.stop()

    def key(self, k):
        from PySide import QtCore
        Q = QtCore.Qt
        if not self.alive():
            self.stop()   # the model was closed under us
            return False
        if k != Q.Key_L:
            self.spin.stop()
        if k == Q.Key_Escape:
            self.stop()
            return True
        if k in (Q.Key_W, Q.Key_Up):
            self.step(1)
            return True
        if k in (Q.Key_S, Q.Key_Down):
            self.step(-1)
            return True
        if k in (Q.Key_A, Q.Key_Left):
            self.yaw += math.radians(10)
        elif k in (Q.Key_D, Q.Key_Right):
            self.yaw -= math.radians(10)
        elif k == Q.Key_Q:
            self.pitch = min(1.35, self.pitch + 0.08)
        elif k == Q.Key_E:
            self.pitch = max(-1.35, self.pitch - 0.08)
        elif k == Q.Key_R:
            self.floor(True)
        elif k == Q.Key_F:
            self.floor(False)
        elif k == Q.Key_L:
            self.spin.stop() if self.spin.isActive() else self.spin.start()
        elif k in (Q.Key_Plus, Q.Key_Equal, Q.Key_Minus):
            self.fov = max(self.FOV[0], min(self.FOV[1], self.fov + (5.0 if k == Q.Key_Minus else -5.0)))
        else:
            return False
        self.aim()
        return True

    def stop(self, restore=True):
        from PySide import QtWidgets
        global _walk
        if _walk is self:
            _walk = None
        self.spin.stop()
        if self.filter is None:
            return
        QtWidgets.QApplication.instance().removeEventFilter(self.filter)
        self.filter = None
        try:
            FreeCAD.removeDocumentObserver(self)
            if self.mdi is not None:
                self.mdi.subWindowActivated.disconnect(self._tab)
        except Exception:
            pass
        alive = self.alive()
        try:
            if alive and restore:
                self.v.setCameraType(self.type0)
                self.v.setCamera(self.cam0)
        except Exception:
            pass
        try:
            if alive and self.cut is not None:
                self.cut()
        except Exception:
            pass
        try:
            __import__("FreeCADGui").getMainWindow().statusBar().clearMessage()
            sync_button()
        except Exception:
            pass


_walk = None


def walking():
    return _walk is not None


def walk(room=None):
    """Start walking (or stop, if already walking); with a room while walking, go to that room."""
    global _walk
    if _walk is not None:
        if room is not None:
            _walk.goto(room)
            return True
        _walk.stop()
        return False
    _walk = Walk(room)
    return True


def _room_menu(menu):
    """The Walk inside button's list: every room, grouped by floor."""
    menu.clear()
    d = FreeCAD.ActiveDocument
    if d is None:
        return
    from .tools import finish
    rs = finish.rooms(d)
    if not rs:
        a = menu.addAction("No rooms in this model")
        a.setEnabled(False)
        return
    by = {}
    for k, (_pts, z, _h) in rs.items():
        by.setdefault(round(z or 0.0), []).append(k)
    for z in sorted(by):
        if len(by) > 1:
            menu.addSection("Floor at %.2f m" % (z / 1000.0))
        for k in sorted(by[z]):
            menu.addAction(k, lambda r=k: _safe_walk(r))


# ------------------------------------------------------------------ toolbar
def install():
    """'AI view' toolbar: Dollhouse and Walk inside, so a person can get into the house without the AI."""
    import FreeCADGui as Gui
    from PySide import QtWidgets
    mw = Gui.getMainWindow()
    if mw.findChild(QtWidgets.QToolBar, "AIViewBar") is not None:
        return
    tb = QtWidgets.QToolBar("AI view", mw)
    tb.setObjectName("AIViewBar")
    a1 = tb.addAction("Dollhouse")
    a1.setCheckable(True)
    a1.toggled.connect(_button_dollhouse)
    a1.setToolTip("Lift the roof and cut the walls at chest height to see every room from above. "
                  "Lit = the cut is on (also when the AI turned it on); click again to see the whole building")
    a2 = tb.addAction("Walk inside")
    a2.setToolTip("Stand inside a room: drag to look around, wheel widens the view, W/S walk, double-click to go "
                  "somewhere, L turns all the way round, Esc leaves. The arrow picks the room")
    a2.triggered.connect(lambda: _safe_walk())
    m = QtWidgets.QMenu(tb)
    m.aboutToShow.connect(lambda: _room_menu(m))
    a2.setMenu(m)
    btn = tb.widgetForAction(a2)
    if btn is not None:
        btn.setPopupMode(QtWidgets.QToolButton.MenuButtonPopup)
    a3 = tb.addAction("Open in Blender")
    a3.setToolTip("See the model rendered live in Blender (real materials, sun, shadows); orbit it freely. "
                  "It follows every change made here")
    a3.triggered.connect(lambda: _safe_blender())
    mw.addToolBar(tb)
    from PySide import QtWidgets as _qw
    mdi = mw.findChild(_qw.QMdiArea)
    if mdi is not None:
        mdi.subWindowActivated.connect(sync_button)  # each model keeps its own cut; the button follows the tab
    mw.workbenchActivated.connect(_tidy_after_draft)   # Draft loads with its workbench, not at start-up
    _tidy_after_draft()


def _tidy_after_draft(*_a):
    """A Draft/BIM command that ends leaves its snap markers, guide lines and plane sheet showing: hide them just
    after the snapper is switched off (pipeline.hide_draft_helpers leaves a running command's markers alone)."""
    import sys
    mod = sys.modules.get("draftguitools.gui_snapper")
    cls = getattr(mod, "Snapper", None)
    if cls is None or getattr(cls, "_aib_tidy", False):
        return
    off0 = cls.off

    def off(self, *a, **k):
        try:
            return off0(self, *a, **k)
        finally:
            try:
                from PySide import QtCore
                from . import pipeline
                QtCore.QTimer.singleShot(400, lambda: pipeline.hide_draft_helpers(grid=False))   # the grid is theirs
            except Exception:
                pass

    cls.off = off
    cls._aib_tidy = True


def _button_dollhouse(on):
    if _walk is not None:
        _walk.cut = None   # the person chose the view: leave walking without putting the old cut back
        _walk.stop()
    dollhouse(on)


def _safe_blender():
    """Open in Blender: the AI's hidden copy exports the model and starts Blender, so this window never pauses
    (a 7,600-object house took seconds here); the window only gives its camera."""
    import FreeCADGui
    bar = FreeCADGui.getMainWindow().statusBar()
    try:
        import json, threading
        from . import pipeline
        from .tools import render
        d = FreeCAD.ActiveDocument
        P = pipeline.PIPE
        if d is None:
            return
        cam = json.dumps(render._camera("current", None))
        if P is None or not FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/AIBridge").GetBool("Pipeline", True):
            r = render.blender_live.__wrapped__(view="current")
            bar.showMessage(r["summary"], 8000)
            return
        bar.showMessage("Opening Blender: the model is being exported in the background...", 15000)

        def go():
            def ask():
                import time
                t0 = time.time()
                try:
                    while True:   # the AI's copy may still be opening the model (it answers 'starting')
                        r = pipeline.rpc(P.port, "blender_live", {"view": "current", "cam": cam}, timeout=900)
                        if r.get("code") != "starting" or time.time() - t0 > 180:
                            break
                        time.sleep(1.0)
                    if not r.get("ok", True):
                        FreeCAD.Console.PrintWarning("Open in Blender: %s\n" % r.get("error"))
                except Exception as e:
                    FreeCAD.Console.PrintWarning("Open in Blender: %s\n" % e)
            threading.Thread(target=ask, daemon=True).start()
        P.prepare(d, go)
    except Exception as e:
        FreeCAD.Console.PrintWarning("Open in Blender: %s\n" % e)


def _safe_walk(room=None):
    try:
        walk(room)
    except Exception as e:
        FreeCAD.Console.PrintWarning("Walk inside: %s\n" % e)
