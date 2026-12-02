"""Watch mode: every AI change is shown the way a person would make it - the command in the command line, its
ribbon button lit, a cursor drawing the geometry point by point - before the object appears."""
import json
import math
import time

import FreeCAD

PARAM = "User parameter:BaseApp/Preferences/Mod/AIBridge"
SPEEDS = {"slow": 1.6, "normal": 1.0, "fast": 0.45}

# tool -> (ribbon command, AutoCAD-style word for the command line)
COMMANDS = {
    "wall": ("Arch_Wall", "WALL"), "walls_from_rect": ("Arch_Wall", "WALL (rectangle)"),
    "walls_from_plan": ("Arch_Wall", "WALL (from plan)"), "door": ("ACADFeel_PlaceDoor", "DOOR"),
    "window": ("ACADFeel_PlaceWindow", "WINDOW"), "slab": ("BIM_Slab", "SLAB"), "roof": ("Arch_Roof", "ROOF"),
    "stairs": ("Arch_Stairs", "STAIRS"), "room": ("Arch_Space", "ROOM"), "level": ("Arch_Level", "LEVEL"),
    "line": ("Draft_Line", "LINE"), "polyline": ("Draft_Wire", "PLINE"), "rect": ("Draft_Rectangle", "RECTANG"),
    "circle": ("Draft_Circle", "CIRCLE"), "arc": ("Draft_ArcTools", "ARC"), "curve": ("Draft_Wire", "SPLINE"),
    "plan_room": ("Draft_Rectangle", "ROOM OUTLINE"), "plan_dimension": ("BIM_DimensionAligned", "DIM"),
    "plan_text": ("BIM_Text", "TEXT"), "move": ("Draft_Move", "MOVE"), "copy": ("BIM_Copy", "COPY"),
    "array": ("Draft_ArrayTools", "ARRAY"), "delete": (None, "ERASE"), "set_prop": (None, "PROPERTIES"),
    "reshape": (None, "EDIT POINTS"), "extrude": (None, "EXTRUDE"), "revolve": (None, "REVOLVE"),
    "boolean": (None, "BOOLEAN"), "box": (None, "BOX"), "cylinder": (None, "CYLINDER"), "sphere": (None, "SPHERE"),
    "band": (None, "PATH/BAND"), "fillet": (None, "FILLET"),
}


def enabled():
    return FreeCAD.GuiUp and FreeCAD.ParamGet(PARAM).GetBool("ShowSteps", True)


def speed():
    return SPEEDS.get(FreeCAD.ParamGet(PARAM).GetString("ShowSpeed", "normal"), 1.0)


def _wait(ms):
    from PySide import QtCore, QtWidgets
    end = time.time() + ms / 1000.0
    while time.time() < end:
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 20)
        time.sleep(0.01)


# ------------------------------------------------------------------ what to draw
def _pts(args):
    from . import units
    from .tools.bim import _points
    pts = []
    try:
        if args.get("points"):
            pts = list(_points(args["points"]))
        elif args.get("polygon"):
            pts = list(_points(args["polygon"]))
        elif args.get("start") and args.get("end"):
            pts = [units.point(args["start"]), units.point(args["end"])]
        elif args.get("width") and args.get("depth") and (args.get("origin") or args.get("corner")):
            o = units.point(args.get("origin") or args.get("corner"))
            w, d = units.length(args["width"]), units.length(args["depth"])
            pts = [o, o + FreeCAD.Vector(w, 0, 0), o + FreeCAD.Vector(w, d, 0), o + FreeCAD.Vector(0, d, 0), o]
        elif args.get("corner") and args.get("width") and (args.get("height") or args.get("length")):
            o = units.point(args["corner"])
            w = units.length(args.get("width") if args.get("length") is None else args["length"])
            h = units.length(args.get("height") if args.get("length") is None else args["width"])
            pts = [o, o + FreeCAD.Vector(w, 0, 0), o + FreeCAD.Vector(w, h, 0), o + FreeCAD.Vector(0, h, 0), o]
        elif args.get("width") and args.get("depth"):
            w, d = units.length(args["width"]), units.length(args["depth"])
            pts = [FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(w, 0, 0), FreeCAD.Vector(w, d, 0), FreeCAD.Vector(0, d, 0),
                   FreeCAD.Vector(0, 0, 0)]
        elif args.get("center") and (args.get("radius") or args.get("diameter")):
            c = units.point(args["center"])
            r = units.length(args["radius"]) if args.get("radius") else units.length(args["diameter"]) / 2
            pts = [c + FreeCAD.Vector(r * math.cos(a), r * math.sin(a), 0)
                   for a in [i * 2 * math.pi / 24 for i in range(25)]]
        elif args.get("at"):
            pts = [units.point(args["at"])]
    except Exception:
        return []
    if pts and str(args.get("closed", "")).lower() in ("1", "true") and pts[0] != pts[-1]:
        pts.append(pts[0])
    return pts


def _targets(doc, args):
    """Objects a step acts on (refs, ref, wall, base...), for highlighting."""
    names = []
    for k in ("refs", "ref", "wall", "base", "tools"):
        v = args.get(k)
        if isinstance(v, str) and v.startswith("["):
            try:
                v = json.loads(v)
            except ValueError:
                pass
        names += v if isinstance(v, list) else ([v] if v else [])
    out = []
    for n in names:
        hits = doc.getObjectsByLabel(str(n)) or ([doc.getObject(str(n))] if doc.getObject(str(n)) else [])
        out += [h for h in hits if h is not None]
    return out


# ------------------------------------------------------------------ the show
class _Sketch:
    """A growing line + cursor marker drawn in the 3D scene (no screen-coordinate guessing)."""

    def __init__(self, view):
        from pivy import coin
        self.view, self.coin = view, coin
        self.root = coin.SoSeparator()
        st = coin.SoDrawStyle()
        st.lineWidth = 3
        st.pointSize = 11
        mat = coin.SoBaseColor()
        mat.rgb = (1.0, 0.62, 0.12)
        self.coords = coin.SoCoordinate3()
        self.lines = coin.SoLineSet()
        self.pcoords = coin.SoCoordinate3()
        self.cursor = coin.SoPointSet()
        for n in (st, mat, self.coords, self.lines):
            self.root.addChild(n)
        cur = coin.SoSeparator()
        cur.addChild(st)
        cm = coin.SoBaseColor()
        cm.rgb = (1.0, 1.0, 1.0)
        cur.addChild(cm)
        cur.addChild(self.pcoords)
        cur.addChild(self.cursor)
        self.root.addChild(cur)
        self.sg = view.getSceneGraph()
        self.sg.addChild(self.root)
        self.cur = None

    def show(self, pts, head):
        self.coords.point.setValues(0, len(pts), [(p.x, p.y, p.z) for p in pts])
        self.lines.numVertices.setValue(len(pts))
        self.pcoords.point.setValues(0, 1, [(head.x, head.y, head.z)])
        if self.cur is not None:
            self.cur.move(head)

    def close(self):
        if self.cur is not None:
            self.cur.close()
        try:
            self.sg.removeChild(self.root)
        except Exception:
            pass


class _Cursor:
    """A mouse-pointer arrow over the 3D view that moves to each point, so the drawing looks hand-made."""

    def __init__(self, view):
        from PySide import QtCore, QtGui, QtWidgets
        import FreeCADGui as Gui
        self.view = view
        gl = [w for w in Gui.getMainWindow().findChildren(QtWidgets.QWidget)
              if w.isVisible() and w.metaObject().className() == "QOpenGLWidget"]
        self.w = max(gl, key=lambda w: w.width() * w.height()) if gl else None
        self.lab = None
        if self.w is None:
            return
        pm = QtGui.QPixmap(26, 30)
        pm.fill(QtCore.Qt.transparent)
        p = QtGui.QPainter(pm)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        arrow = QtGui.QPolygonF([QtCore.QPointF(*xy) for xy in
                                 ((2, 2), (2, 24), (8, 18), (12, 27), (16, 25), (12, 16), (20, 16))])
        p.setPen(QtGui.QPen(QtGui.QColor("black"), 1.5))
        p.setBrush(QtGui.QColor("white"))
        p.drawPolygon(arrow)
        p.end()
        self.mw = Gui.getMainWindow()
        self.lab = QtWidgets.QLabel(self.mw)  # over the whole window: it can visit the ribbon, then the drawing
        self.lab.setPixmap(pm)
        self.lab.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        self.lab.resize(26, 30)

    def move(self, pt):
        if self.lab is None:
            return
        px, py = self.view.getPointOnViewport(pt)
        vw, vh = self.view.getSize()
        x, y = px * self.w.width() / vw, self.w.height() - py * self.w.height() / vh
        from PySide import QtCore
        self._to(self.w.mapTo(self.mw, QtCore.QPoint(int(x), int(y))))

    def _to(self, p):
        self.lab.move(p.x() - 2, p.y() - 2)
        self.lab.show()
        self.lab.raise_()

    def glide_widget(self, widget, ms):
        """Glide to a button and press it, like a person reaching for the command."""
        if self.lab is None or widget is None:
            return
        from PySide import QtCore
        end = widget.mapTo(self.mw, widget.rect().center())
        start = self.lab.pos() if self.lab.isVisible() else QtCore.QPoint(end.x() + 160, end.y() + 220)
        for i in range(1, 9):
            t = i / 8.0
            self._to(QtCore.QPoint(int(start.x() + (end.x() - start.x()) * t), int(start.y() + (end.y() - start.y()) * t)))
            _wait(ms / 8.0)
        widget.setDown(True)
        _wait(140)
        widget.setDown(False)

    def close(self):
        if self.lab is not None:
            self.lab.deleteLater()
            self.lab = None


def _all_visible(view, pts):
    vw, vh = view.getSize()
    for p in pts:
        x, y = view.getPointOnViewport(p)
        if not (0.04 * vw < x < 0.96 * vw and 0.04 * vh < y < 0.96 * vh):
            return False
    return True


FLASH_CSS = "QToolButton{background:#7a4a10;border:1px solid #ff9f1f;border-radius:3px;}"


def _ribbon_flash(cmd):
    from PySide import QtWidgets
    import FreeCADGui as Gui
    if not cmd:
        return None
    rib = Gui.getMainWindow().findChild(QtWidgets.QWidget, "AcadRibbon")
    btn = None
    if rib is not None and rib.isVisible():
        btn = next((b for b in getattr(rib, "buttons", []) if getattr(b, "_cmd", None) == cmd), None)
    if btn is None:
        return _toolbar_flash(cmd)
    stack = getattr(rib, "stack", None)
    if stack is not None:
        for i in range(stack.count()):
            if stack.widget(i).isAncestorOf(btn):
                rib._show(i)
                break
    btn._show_old_css = btn.styleSheet()
    btn.setStyleSheet(FLASH_CSS)
    return btn


def _toolbar_flash(cmd):
    """No ribbon (classic toolbars): light the visible toolbar button that runs cmd."""
    from PySide import QtWidgets
    import FreeCADGui as Gui
    try:
        acts = set(Gui.Command.get(cmd).getAction())
    except Exception:
        return None
    for tb in Gui.getMainWindow().findChildren(QtWidgets.QToolBar):
        if not tb.isVisible():
            continue
        for b in tb.findChildren(QtWidgets.QToolButton):
            if b.isVisible() and b.defaultAction() in acts:
                b._show_old_css = b.styleSheet()
                b.setStyleSheet(FLASH_CSS)
                return b
    return None


def _say(text):
    try:
        from acadfeel import bootstrap
        cl = bootstrap.cmdline()
        if cl is not None:
            cl.say(text)
    except Exception:
        pass


def _status(text):
    try:
        import FreeCADGui as Gui
        Gui.getMainWindow().statusBar().showMessage(text, 4000)
    except Exception:
        pass


def _bim_workbench():
    """The highlighted buttons live on the BIM toolbars; show them if another workbench is up."""
    import FreeCADGui as Gui
    try:
        if Gui.activeWorkbench().name() != "BIMWorkbench":
            Gui.activateWorkbench("BIMWorkbench")
    except Exception:
        pass


def before(tool, args, label=None):
    """Show what the AI is about to do. Never raises: the show must not change what the tool does."""
    if not enabled() or tool not in COMMANDS:
        return None
    try:
        import FreeCADGui as Gui
        doc = FreeCAD.ActiveDocument
        gd = Gui.ActiveDocument
        view = gd.ActiveView if gd is not None else None
        cmd, word = COMMANDS[tool]
        k = speed()
        pts = _pts(args)
        brief = ", ".join("%s=%s" % (a, v) for a, v in args.items() if a not in ("name",) and v not in (None, ""))[:120]
        _say("AI ▸ %s  %s" % (word, brief))
        _status("AI: %s %s" % (word.lower(), label or args.get("name") or ""))
        _bim_workbench()
        btn = _ribbon_flash(cmd)
        try:
            cur = _Cursor(view) if view is not None else None
        except Exception:
            cur = None
        if cur is not None and btn is not None:
            cur.glide_widget(btn, 500 * k)
        targets = _targets(doc, args) if doc else []
        if targets:
            Gui.Selection.clearSelection()
            for o in targets:
                Gui.Selection.addSelection(o)
        _wait(350 * k)
        sk = None
        if view is not None and pts and hasattr(view, "getSceneGraph"):
            sk = _Sketch(view)
            sk.cur = cur
            if not _all_visible(view, pts):
                sk.show(pts, pts[0])  # the whole path is in the scene, so ViewFit frames it before drawing
                Gui.SendMsgToActiveView("ViewFit")
                _wait(250)
            if len(pts) == 1:
                sk.show(pts, pts[0])
                _wait(400 * k)
            else:
                per = max(60.0, min(450.0, 1400.0 / (len(pts) - 1))) * k
                for i in range(1, len(pts)):
                    a, b = pts[i - 1], pts[i]
                    for t in (0.33, 0.66, 1.0):  # the line grows like a drag, not a jump
                        head = a + (b - a) * t
                        sk.show(pts[:i] + [head], head)
                        _wait(per / 3)
        if sk is None and cur is not None:
            cur.close()
        return {"btn": btn, "sketch": sk, "targets": targets}
    except Exception as e:
        FreeCAD.Console.PrintLog("AIBridge showcase: %s\n" % e)
        return None


_framed = {}


def _keep_in_view(doc):
    """Re-frame only when the model has grown past what was last framed, so the camera doesn't jump every step."""
    import FreeCADGui as Gui
    bb = FreeCAD.BoundBox()
    for o in doc.Objects:
        sh = getattr(o, "Shape", None)
        vo = getattr(o, "ViewObject", None)
        if sh is not None and not sh.isNull() and vo is not None and vo.Visibility:
            bb.add(sh.BoundBox)
    if not bb.isValid():
        return
    old = _framed.get(doc.Name)
    if old is None or not (old.isInside(bb.getPoint(0)) and old.isInside(bb.getPoint(6))):
        grown = FreeCAD.BoundBox(bb)
        grown.enlarge(max(bb.XLength, bb.YLength, 1000.0) * 0.25)
        _framed[doc.Name] = grown
        Gui.SendMsgToActiveView("ViewFit")


def after(state, result):
    if not state:
        return
    try:
        import FreeCADGui as Gui
        if state.get("sketch"):
            state["sketch"].close()
        if state.get("btn") is not None:
            state["btn"].setStyleSheet(getattr(state["btn"], "_show_old_css", ""))
        doc = FreeCAD.ActiveDocument
        ids = [result.get("id")] + list(result.get("ids") or []) if isinstance(result, dict) else []
        made = [o for i in ids if i and doc for o in doc.getObjectsByLabel(str(i))]
        Gui.Selection.clearSelection()
        for o in made:
            Gui.Selection.addSelection(o)
        _keep_in_view(doc)
        if result.get("ok", True) and result.get("summary"):
            _say("   %s" % result["summary"][:160])
        _wait(450 * speed())
        Gui.Selection.clearSelection()
    except Exception as e:
        FreeCAD.Console.PrintLog("AIBridge showcase: %s\n" % e)
