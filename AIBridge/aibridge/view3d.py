"""Seeing the inside of a building: a dollhouse cut (roof and ceilings off, walls cut at chest height) and a walk-in
camera (W/S forward-back, A/D turn, Q/E look up/down, R/F rise/sink, Esc leaves). View only: the model is untouched."""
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


def _aim(v, pos, yaw, pitch):
    from pivy import coin
    if v.getCameraType() != "Perspective":
        v.setCameraType("Perspective")
    cam = v.getCameraNode()
    cam.position.setValue(pos.x, pos.y, pos.z)
    dv = FreeCAD.Vector(math.cos(yaw) * math.cos(pitch), math.sin(yaw) * math.cos(pitch), math.sin(pitch))
    t = pos + dv * 3000.0
    cam.pointAt(coin.SbVec3f(t.x, t.y, t.z), coin.SbVec3f(0, 0, 1))
    cam.heightAngle.setValue(math.radians(62))
    cam.focalDistance.setValue(3000.0)
    cam.nearDistance.setValue(50.0)
    cam.farDistance.setValue(500000.0)  # offscreen pictures use these as given (no auto clipping)


class Walk:
    """Keys move the camera like a person walking through the house."""

    def __init__(self, room=None):
        from PySide import QtCore, QtWidgets
        import FreeCADGui as Gui
        self.v = _view()
        self.d = FreeCAD.ActiveDocument
        if self.v is None or self.d is None:
            raise RuntimeError("no 3D view")
        self.cam0 = self.v.getCamera()
        self.type0 = self.v.getCameraType()
        self.cut = is_dollhouse(self.d)
        if self.cut:
            dollhouse(False, d=self.d, v=self.v)  # walking inside: whole walls and ceilings
        self.pos, self.yaw, self.pitch = place_inside(self.v, self.d, room)
        gl = [w for w in Gui.getMainWindow().findChildren(QtWidgets.QWidget)
              if w.isVisible() and w.metaObject().className() == "QOpenGLWidget"]
        self.w = max(gl, key=lambda w: w.width() * w.height()) if gl else None
        walk = self

        class F(QtCore.QObject):
            def eventFilter(self, obj, ev):
                if ev.type() == QtCore.QEvent.KeyPress:
                    f = QtWidgets.QApplication.focusWidget()
                    if isinstance(f, (QtWidgets.QLineEdit, QtWidgets.QPlainTextEdit, QtWidgets.QTextEdit,
                                      QtWidgets.QAbstractSpinBox)) and ev.key() != QtCore.Qt.Key_Escape:
                        return False  # typing in the chat or command line is not walking
                    return walk.key(ev.key())
                if ev.type() == QtCore.QEvent.Wheel and walk.w is not None and (
                        obj is walk.w or (isinstance(obj, QtWidgets.QWidget) and walk.w.isAncestorOf(obj))):
                    walk.step(1 if ev.angleDelta().y() > 0 else -1, 0)
                    return True
                return False
        self.filter = F()
        app = QtWidgets.QApplication.instance()
        app.installEventFilter(self.filter)
        self.hint()

    def hint(self):
        try:
            Gui = __import__("FreeCADGui")
            Gui.getMainWindow().statusBar().showMessage(
                "Walking inside: W/S or arrows forward/back, A/D turn, Q/E look up/down, R/F up/down a level, "
                "mouse wheel steps, Esc to leave", 0)
        except Exception:
            pass

    def step(self, fwd, side):
        dv = FreeCAD.Vector(math.cos(self.yaw), math.sin(self.yaw), 0)
        self.pos = self.pos + dv * (fwd * 300.0)
        _aim(self.v, self.pos, self.yaw, self.pitch)

    def key(self, k):
        from PySide import QtCore
        Q = QtCore.Qt
        if k == Q.Key_Escape:
            self.stop()
            return True
        if k in (Q.Key_W, Q.Key_Up):
            self.step(1, 0)
        elif k in (Q.Key_S, Q.Key_Down):
            self.step(-1, 0)
        elif k in (Q.Key_A, Q.Key_Left):
            self.yaw += math.radians(12)
        elif k in (Q.Key_D, Q.Key_Right):
            self.yaw -= math.radians(12)
        elif k == Q.Key_Q:
            self.pitch = min(1.2, self.pitch + 0.1)
        elif k == Q.Key_E:
            self.pitch = max(-1.2, self.pitch - 0.1)
        elif k == Q.Key_R:
            self.pos.z += 300.0
        elif k == Q.Key_F:
            self.pos.z -= 300.0
        else:
            return False
        _aim(self.v, self.pos, self.yaw, self.pitch)
        return True

    def stop(self):
        from PySide import QtWidgets
        QtWidgets.QApplication.instance().removeEventFilter(self.filter)
        try:
            self.v.setCameraType(self.type0)
            self.v.setCamera(self.cam0)
            if self.cut:
                dollhouse(True, d=self.d, v=self.v)
            __import__("FreeCADGui").getMainWindow().statusBar().clearMessage()
        except Exception:
            pass
        global _walk
        _walk = None


_walk = None


def walk(room=None):
    """Start walking (or stop, if already walking)."""
    global _walk
    if _walk is not None:
        _walk.stop()
        return False
    _walk = Walk(room)
    return True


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
    a1.setToolTip("Lift the roof and cut the walls at chest height to see every room from above")
    a1.toggled.connect(lambda on: dollhouse(on))
    a2 = tb.addAction("Walk inside")
    a2.setToolTip("Stand inside the house: W/S walk, A/D turn, Q/E look up/down, Esc to leave")
    a2.triggered.connect(lambda: _safe_walk())
    a3 = tb.addAction("Open in Blender")
    a3.setToolTip("See the model rendered live in Blender (real materials, sun, shadows); orbit it freely. "
                  "It follows every change made here")
    a3.triggered.connect(lambda: _safe_blender())
    mw.addToolBar(tb)


def _safe_blender():
    try:
        from .tools import render
        r = render.blender_live.__wrapped__(view="current")
        __import__("FreeCADGui").getMainWindow().statusBar().showMessage(r["summary"], 8000)
    except Exception as e:
        FreeCAD.Console.PrintWarning("Open in Blender: %s\n" % e)


def _safe_walk():
    try:
        walk()
    except Exception as e:
        FreeCAD.Console.PrintWarning("Walk inside: %s\n" % e)
