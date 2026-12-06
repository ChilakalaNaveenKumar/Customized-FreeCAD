"""Watch mode: every AI change is shown the way a person would make it - the command in the command line, its
ribbon button lit, a cursor drawing the geometry point by point - before the object appears."""
import json
import math
import time

import os

import FreeCAD

PARAM = "User parameter:BaseApp/Preferences/Mod/AIBridge"
SPEEDS = {"slow": 1.8, "medium": 0.9, "normal": 0.9, "fast": 0.4}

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
    "band": (None, "PATH/BAND"), "fillet": (None, "FILLET"), "furniture": ("Arch_Equipment", "FURNITURE"),
    "finish": ("Arch_SetMaterial", "FINISH"), "palette": ("Arch_SetMaterial", "PALETTE"),
    "paint": ("Arch_SetMaterial", "PAINT"), "ceiling": ("BIM_Slab", "CEILING"),
    "furnish_from_plan": ("Arch_Equipment", "FURNISH"), "python": (None, "SCRIPT"),
    "schematic": ("Draft_Wire", "SCHEMATIC"), "drawing_set": ("Draft_Wire", "DRAWINGS"),
    "component": ("Arch_Equipment", "COMPONENT"), "explode": (None, "EXPLODE"), "parts_sheet": (None, "PARTS SHEET"),
    "block_diagram": (None, "DIAGRAM"),
}


def enabled():
    # the hidden worker shows nobody anything: the window animates the steps when they land there
    if FreeCAD.GuiUp:
        from . import view3d
        if view3d.walking():
            return False   # the person is walking inside: the AI's edits land, its camera stays out of the way
    return FreeCAD.GuiUp and not os.environ.get("AIBRIDGE_WORKER") and FreeCAD.ParamGet(PARAM).GetBool("ShowSteps", True)


def speed():
    return SPEEDS.get(FreeCAD.ParamGet(PARAM).GetString("ShowSpeed", "fast"), 0.4)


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
        done = getattr(self, "done", [])
        allp = [p for run in done for p in run] + list(pts)
        self.coords.point.setNum(len(allp))
        self.coords.point.setValues(0, len(allp), [(p.x, p.y, p.z) for p in allp])
        self.lines.numVertices.setValues(0, len(done) + 1, [len(r) for r in done] + [len(pts)])
        self.lines.numVertices.setNum(len(done) + 1)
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


# ------------------------------------------------------------------ build animation (view only, the document is untouched)
class _Anim:
    """A transform in front of one object's scene node, animated back to identity, then removed."""

    def __init__(self, o):
        from pivy import coin
        self.vo = o.ViewObject
        self.node = coin.SoTransform()
        self.vo.RootNode.insertChild(self.node, 0)
        self.bb = o.Shape.BoundBox

    def set(self, scale=(1.0, 1.0, 1.0), center=(0.0, 0.0, 0.0), move=(0.0, 0.0, 0.0)):
        self.node.center.setValue(*center)
        self.node.scaleFactor.setValue(*[max(v, 1e-3) for v in scale])
        self.node.translation.setValue(*move)

    def hide(self, on):
        """Hide without touching the document (Visibility would mark it edited): the display-mode switch."""
        from pivy import coin
        root = self.vo.RootNode
        for i in range(root.getNumChildren()):
            ch = root.getChild(i)
            if ch.isOfType(coin.SoSwitch.getClassTypeId()):
                if on:
                    self._mode = ch.whichChild.getValue()
                    ch.whichChild.setValue(-1)
                elif getattr(self, "_mode", None) is not None:
                    ch.whichChild.setValue(self._mode)
                    self._mode = None
                return

    def done(self):
        self.hide(False)
        try:
            self.vo.RootNode.removeChild(self.node)
        except Exception:
            pass


def _ease(t):
    return 1 - (1 - t) ** 3


def _style_of(o):
    """How a new object arrives: walls rise, roofs come down, slabs spread, furniture drops in, the rest grows."""
    import Draft
    t = Draft.getType(o)
    if "AIKind" in o.PropertiesList:
        return "drop"
    if t == "Wall":
        return "rise"
    if t == "Roof":
        return "lower"
    if t in ("Structure", "Slab") or getattr(o, "IfcType", "") in ("Slab", "Covering"):
        return "spread"
    if t in ("Window", "Door", "Stairs", "Equipment", "Space"):
        return "grow"
    if o.TypeId.startswith("Part::") or t in ("Component",):
        return "grow"
    return None  # 2D drafting: the cursor already drew it


def _frame(a, style, t):
    bb = a.bb
    c = (bb.Center.x, bb.Center.y, bb.Center.z)
    e = _ease(t)
    if style == "rise":
        a.set((1, 1, e), (c[0], c[1], bb.ZMin))
    elif style == "lower":
        a.set((1, 1, 1), c, (0, 0, (1 - e) * max(bb.ZLength, 1500.0)))
    elif style == "spread":
        a.set((e, 1, 1), (bb.XMin, c[1], c[2]))
    elif style == "drop":
        a.set((1, 1, 1), c, (0, 0, (1 - e) * 900.0))
    else:
        a.set((e, e, e), c)


def _animate(objs, cur, view):
    """Play the arrival of new objects one by one (walls) or together (the rest), with the cursor on each."""
    k = speed()
    asms = [o for o in objs if o.TypeId == "App::Part" and "AIKind" in o.PropertiesList]
    objs = [o for o in objs if "AIPart" not in o.PropertiesList and o not in asms]
    # one call must finish within the AI's command timeout: share ~75 s between the pieces
    each = min(7000.0 * k, 75000.0 / max(len(asms), 1))
    for a in asms:
        _assemble(a, cur, view, each)
    flat = [o for o in objs if _style_of(o) is None and getattr(o, "ViewObject", None) is not None
            and o.ViewObject.Visibility and o.TypeId != "App::DocumentObjectGroup"]
    if len(flat) > 3:
        _draw_in_order(flat, cur, k)   # a drawing appears stroke by stroke, the way a person draws it
    todo = []
    for o in objs:
        vo = getattr(o, "ViewObject", None)
        sh = getattr(o, "Shape", None)
        if vo is None or not vo.Visibility or sh is None or sh.isNull():
            continue
        st = _style_of(o)
        if st:
            todo.append((o, st))
    if not todo:
        return
    if view is not None and any(st in ("rise", "lower", "drop") for _o, st in todo):
        try:  # walls rising can't be seen from straight above (the plan view): tilt to 3D first
            dv = view.getViewDirection()
            if abs(dv.z) > 0.95:
                view.viewIsometric()
                view.fitAll()
        except Exception:
            pass
    items = []
    for o, st in todo:
        try:
            a = _Anim(o)
            _frame(a, st, 0.0)
            items.append((o, st, a))
        except Exception:
            pass
    if not items:
        return
    walls = [it for it in items if it[1] == "rise"]
    rest = [it for it in items if it[1] != "rise"]
    each = max(350.0, min(1100.0, 4500.0 / max(len(walls), 1))) * k
    try:
        for o, st, a in walls:
            if cur is not None:
                cur.move(a.bb.Center)
            _play([(st, a)], each)
        if rest:
            if cur is not None:
                cur.move(rest[0][2].bb.Center)
            _play([(st, a) for _o, st, a in rest], 1000.0 * k)
    finally:
        for _o, _st, a in items:
            a.done()


def _assemble(asm, cur, view, budget):
    """A piece of furniture is put together in front of the user: structure first, part by part, each named in the
    command line with its size, then the fixings."""
    from . import units
    kids = [c for c in asm.Group if "AIPart" in c.PropertiesList and getattr(c, "ViewObject", None) is not None
            and not c.Shape.isNull()]
    if not kids:
        return
    k = speed()
    main = [c for c in kids if not c.AIHardware]
    hw = [c for c in kids if c.AIHardware]
    anims = []
    try:
        for c in kids:
            a = _Anim(c)
            a.hide(True)  # hidden until its turn
            anims.append((c, a))
        by = dict((c.Name, a) for c, a in anims)
        _say("AI ▸ ASSEMBLE %s (%s): %d parts, %d fixings" % (asm.Label, getattr(asm, "AISize", ""), len(main),
                                                                    len(hw)))
        steps = []  # runs of the same part (books, slats, foliage) arrive together
        for c in main:
            base = c.AIPart.rstrip("0123456789 ").strip()
            if steps and steps[-1][0] == base:
                steps[-1][1].append(c)
            else:
                steps.append((base, [c]))
        per = max(60.0, min(450.0 * k, budget * 0.85 / max(len(steps), 1)))
        for base, group in steps:
            bb = by[group[0].Name].bb
            if cur is not None:
                cur.move(asm.Placement.multVec(bb.Center))
            dims = sorted([bb.XLength, bb.YLength, bb.ZLength], reverse=True)
            _say("   + %s%s  %s  (%s)" % (("%d x " % len(group)) if len(group) > 1 else "", base if len(group) > 1
                                          else group[0].AIPart, " x ".join(units.fmt_len(x) for x in dims),
                                          group[0].AIMaterial))
            for c in group:
                by[c.Name].hide(False)
            n = max(4, int(per / 35))
            for i in range(1, n + 1):
                e = _ease(i / float(n))
                for c in group:
                    a = by[c.Name]
                    ctr = a.bb.Center
                    a.set((1, 1, 1), (ctr.x, ctr.y, ctr.z), (0, 0, (1 - e) * 250.0))
                _wait(per / n)
        if hw:
            counts = {}
            for c in hw:
                counts[c.AISpec or c.AIPart] = counts.get(c.AISpec or c.AIPart, 0) + 1
            _say("   + fixings: " + ", ".join("%d x %s" % (n, sp) for sp, n in counts.items()))
            for c in hw:
                by[c.Name].set((1e-3, 1e-3, 1e-3), tuple(by[c.Name].bb.Center))
                by[c.Name].hide(False)
            hms = min(700.0 * k, budget * 0.15)
            n = max(4, int(hms / 35))
            for i in range(1, n + 1):
                e = _ease(i / float(n))
                for c in hw:
                    a = by[c.Name]
                    ctr = a.bb.Center
                    a.set((e, e, e), (ctr.x, ctr.y, ctr.z))
                _wait(hms / n)
    finally:
        for _c, a in anims:
            a.done()


def _draw_in_order(flat, cur, k):
    anims = []
    try:
        for o in flat:
            try:
                a = _Anim(o)
                a.hide(True)
                anims.append((o, a))
            except Exception:
                pass
        per = max(25.0, min(250.0, 30000.0 * k / max(len(anims), 1)))   # whole sheet in about 30 s or less
        for o, a in anims:
            a.hide(False)
            if cur is not None:
                try:
                    cur.move(o.Shape.BoundBox.Center)
                except Exception:
                    pass
            _wait(per)
    finally:
        for _o, a in anims:
            a.done()


def _play(pairs, ms):
    n = max(6, int(ms / 35))
    for i in range(1, n + 1):
        for st, a in pairs:
            _frame(a, st, i / float(n))
        _wait(ms / n)


def _changed(objs, was_at, cur):
    """An edit to existing objects: a moved one slides over from where it was, anything else pulses once."""
    items = []
    for o in objs:
        try:
            if o.ViewObject is not None and o.ViewObject.Visibility and not o.Shape.isNull():
                items.append((o, _Anim(o)))
        except Exception:
            pass
    if not items:
        return
    if cur is not None:
        cur.move(items[0][1].bb.Center)
    ms = 900.0 * speed()
    n = max(8, int(ms / 35))
    try:
        for i in range(1, n + 1):
            t = i / float(n)
            for o, a in items:
                c = a.bb.Center
                old = was_at.get(o.Name)
                if old is not None and (old - c).Length > 1.0:
                    dv = (old - c) * (1 - _ease(t))
                    a.set((1, 1, 1), (c.x, c.y, c.z), (dv.x, dv.y, dv.z))
                else:
                    sc = 1 + 0.06 * math.sin(math.pi * t)
                    a.set((sc, sc, sc), (c.x, c.y, c.z))
            _wait(ms / n)
    finally:
        for _o, a in items:
            a.done()


def _trace_rooms(view, doc, cur, k):
    """Before walls go up on a floor plan: the cursor runs round every room outline the walls will follow."""
    try:
        from .tools.plan import _rooms
        rooms = _rooms(doc)
    except Exception:
        return None
    if not rooms:
        return None
    sk = _Sketch(view)
    sk.cur = cur
    sk.done = []
    _say("   tracing %d room outlines: exterior walls go outside them, interior walls on the shared edges"
         % len(rooms))
    per = max(120.0, min(500.0, 6000.0 / max(sum(len(p) for _o, p in rooms), 1))) * k
    for o, ps in rooms:
        loop = [FreeCAD.Vector(p.x, p.y, p.z + 5) for p in ps] + [FreeCAD.Vector(ps[0].x, ps[0].y, ps[0].z + 5)]
        for i in range(1, len(loop)):
            a, b = loop[i - 1], loop[i]
            for t in (0.34, 0.67, 1.0):
                head = a + (b - a) * t
                sk.show(loop[:i] + [head], head)
                _wait(per / 3)
        sk.done.append(loop)
    return sk


def _vanish(objs):
    """Before an erase: the objects shrink away so the user sees what is removed."""
    items = []
    for o in objs:
        try:
            if getattr(o, "ViewObject", None) is not None and o.ViewObject.Visibility and not o.Shape.isNull():
                items.append(_Anim(o))
        except Exception:
            pass
    n = max(6, int(600 * speed() / 35))
    for i in range(1, n + 1):
        e = 1 - _ease(i / float(n))
        for a in items:
            c = a.bb.Center
            a.set((e, e, e), (c.x, c.y, c.z))
        _wait(600 * speed() / n)
    return items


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
        if tool in ("furniture", "finish", "palette", "paint", "furnish_from_plan") and doc is not None and not (
                tool == "furniture" and str(args.get("plan_only", "")).lower() in ("1", "true", "yes")):
            from . import view3d
            if not view3d.is_dollhouse(doc):
                view3d.dollhouse(True, d=doc)  # furniture and finishes are inside: lift the roof so they show
                Gui.ActiveDocument.ActiveView.viewIsometric()
                Gui.SendMsgToActiveView("ViewFit")
                _wait(300)
        btn = _ribbon_flash(cmd)
        try:
            cur = _Cursor(view) if view is not None else None
        except Exception:
            cur = None
        if cur is not None and btn is not None:
            cur.glide_widget(btn, 700 * k)
        targets = _targets(doc, args) if doc else []
        if targets:
            Gui.Selection.clearSelection()
            for o in targets:
                Gui.Selection.addSelection(o)
        if btn is not None or targets or pts:
            _wait(350 * k)   # nothing to point at (a script, a query): don't make the user wait
        sk = None
        if tool == "walls_from_plan" and view is not None and doc is not None:
            sk = _trace_rooms(view, doc, cur, k)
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
                per = max(220.0, min(800.0, 2600.0 / (len(pts) - 1))) * k
                for i in range(1, len(pts)):
                    a, b = pts[i - 1], pts[i]
                    for t in (0.2, 0.4, 0.6, 0.8, 1.0):  # the line grows like a drag, not a jump
                        head = a + (b - a) * t
                        sk.show(pts[:i] + [head], head)
                        _wait(per / 5)
        gone = _vanish(targets) if tool == "delete" else []
        was_at = {o.Name: o.Shape.BoundBox.Center for o in targets
                  if getattr(o, "Shape", None) is not None and not o.Shape.isNull()}
        return {"btn": btn, "sketch": sk, "targets": targets, "cur": cur, "gone": gone, "was_at": was_at,
                "before": set(o.Name for o in doc.Objects) if doc else set(), "view": view, "tool": tool}
    except Exception as e:
        FreeCAD.Console.PrintLog("AIBridge showcase: %s\n" % e)
        return None


_framed = {}


def _frame_box(objs):
    bb = FreeCAD.BoundBox()
    for o in objs:
        sh = getattr(o, "Shape", None)
        vo = getattr(o, "ViewObject", None)
        if sh is None or vo is None or "AIPart" in o.PropertiesList:
            continue  # furniture parts are in their assembly's coordinates
        if not sh.isNull() and vo.Visibility:
            bb.add(sh.BoundBox)
    return bb


def _keep_in_view(doc, changed=None):
    """Re-frame only when the model has grown past what was last framed, so the camera doesn't jump every step.
    changed: names the last AI call created or changed; the rest of the model already lay inside the frame."""
    import FreeCADGui as Gui
    old = _framed.get(doc.Name)
    if old is not None and changed is not None:
        bb = _frame_box([o for o in (doc.getObject(n) for n in changed) if o is not None])
        if not bb.isValid() or (old.isInside(bb.getPoint(0)) and old.isInside(bb.getPoint(6))):
            return
    bb = _frame_box(doc.Objects)
    if not bb.isValid():
        return
    if old is None or not (old.isInside(bb.getPoint(0)) and old.isInside(bb.getPoint(6))):
        grown = FreeCAD.BoundBox(bb)
        grown.enlarge(max(bb.XLength, bb.YLength, 1000.0) * 0.25)
        _framed[doc.Name] = grown
        Gui.SendMsgToActiveView("ViewFit")


def cancel(state):
    """The step did not land: take the show down (drawn path, lit button, pointer) without animating anything."""
    if not state:
        return
    try:
        if state.get("sketch"):
            state["sketch"].cur = None
            state["sketch"].close()
        for a in state.get("gone") or []:
            a.done()
        if state.get("btn") is not None:
            state["btn"].setStyleSheet(getattr(state["btn"], "_show_old_css", ""))
        __import__("FreeCADGui").Selection.clearSelection()
    except Exception as e:
        FreeCAD.Console.PrintLog("AIBridge showcase: %s\n" % e)
    finally:
        if state.get("cur") is not None:
            state["cur"].close()


def after(state, result):
    if not state:
        return
    try:
        import FreeCADGui as Gui
        if state.get("sketch"):
            state["sketch"].cur = None
            state["sketch"].close()
        for a in state.get("gone") or []:
            a.done()
        if state.get("btn") is not None:
            state["btn"].setStyleSheet(getattr(state["btn"], "_show_old_css", ""))
        doc = FreeCAD.ActiveDocument
        ids = [result.get("id")] + list(result.get("ids") or []) if isinstance(result, dict) else []
        made = [o for i in ids if i and doc for o in doc.getObjectsByLabel(str(i))]
        Gui.Selection.clearSelection()
        from . import registry
        last = registry.LAST
        _keep_in_view(doc, last["names"] if last.get("doc") == getattr(doc, "Name", None) and result.get("ok") else None)
        new = [o for o in doc.Objects if o.Name not in state.get("before", set())] if doc else []
        _animate(new, state.get("cur"), state.get("view"))
        if not new and state.get("tool") != "delete":
            _changed([o for o in state.get("targets") or [] if o.Document is doc], state.get("was_at") or {},
                     state.get("cur"))
        for o in made:
            Gui.Selection.addSelection(o)
        if result.get("ok", True) and result.get("summary"):
            _say("   %s" % result["summary"].split(". What changed")[0][:200])
        for line in (result.get("changes") or [])[:20]:
            _say("   changed: %s" % line)
        if made or new:
            _wait(450 * speed())
        Gui.Selection.clearSelection()
    except Exception as e:
        FreeCAD.Console.PrintLog("AIBridge showcase: %s\n" % e)
    finally:
        if state.get("cur") is not None:
            state["cur"].close()

