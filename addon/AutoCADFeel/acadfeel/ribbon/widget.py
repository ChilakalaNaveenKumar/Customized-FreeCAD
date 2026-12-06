"""Ribbon widget: quick access + tab row + scrolling panel area + fixed Finish group."""
import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from .. import runner
from . import finish, icons, layouts

QSS = """
#AcadRibbon {background:#2B2B30;}
#AcadRibbon QToolButton {color:#D8D8DC;border:1px solid transparent;border-radius:3px;background:transparent;
  font-size:13px;padding:1px 3px;}
#AcadRibbon QToolButton:hover {background:#3A3A42;border-color:#4A4A55;}
#AcadRibbon QToolButton:pressed,#AcadRibbon QToolButton:checked {background:#44444E;border-color:#5A5A66;}
#AcadRibbon QToolButton:disabled {color:#77777F;}
#AcadRibbon QToolButton::menu-indicator {image:none;}
#AcadRibbon QToolButton[tab="true"] {font-size:14px;padding:2px 14px;border-radius:0;border-bottom:2px solid transparent;}
#AcadRibbon QLabel[caption="true"] {color:#A8A8B2;font-size:11px;}
#AcadRibbon QFrame[panel="true"] {border-right:1px solid #3F3F48;}
#AcadRibbon QScrollArea {border:none;background:transparent;}
#AcadRibbon QMenu {background:#2B2B30;color:#D8D8DC;border:1px solid #4A4A55;}
#AcadRibbon QMenu::item {padding:3px 18px 3px 6px;}
#AcadRibbon QMenu::item:selected {background:#44444E;}
"""
LARGE_H, SMALL_H, ROW_H, TAB_H = 84, 30, 96, 30
CAMERA = {"Std_OrthographicCamera": "Orthographic", "Std_PerspectiveCamera": "Perspective"}
BIG, SMALL = 44, 24  # icon sizes (logical px)


def _fm():
    # metrics for the stylesheet's 13px button font (b.font() doesn't reflect it yet)
    f = QtGui.QFont()
    f.setPixelSize(13)
    return QtGui.QFontMetrics(f)


def _split(spec):
    cmd, _, label = spec.partition("|")
    return cmd, label or cmd


GROUP_FALLBACK = {
    "Draft_ArcTools": ["Draft_Arc", "Draft_Arc_3Points"],
    "Draft_ArrayTools": ["Draft_OrthoArray", "Draft_PolarArray", "Draft_CircularArray", "Draft_PathArray",
                         "Draft_PathLinkArray", "Draft_PointArray", "Draft_PointLinkArray"],
}


def _cmds():
    return set(Gui.listCommands())


class Ribbon(QtWidgets.QWidget):
    def __init__(self, mw):
        super().__init__(mw)
        self.mw, self.missing, self.buttons = mw, [], []
        self.fin = finish.State(mw)
        self.setObjectName("AcadRibbon")
        self.setStyleSheet(QSS)
        self.setFixedHeight(TAB_H + ROW_H + 24)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.tabrow = QtWidgets.QHBoxLayout()
        self.tabrow.setContentsMargins(4, 0, 4, 0)
        self.tabrow.setSpacing(0)
        trw = QtWidgets.QWidget()
        trw.setFixedHeight(TAB_H)
        trw.setLayout(self.tabrow)
        v.addWidget(trw)
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.scroll, 1)
        self.finbox = self._finish_group()
        row.addWidget(self.finbox, 0)
        rw = QtWidgets.QWidget()
        rw.setLayout(row)
        v.addWidget(rw, 1)
        self.group = QtWidgets.QButtonGroup(self)
        self.group.setExclusive(True)
        self.tabs = {}
        self.wb = None
        # no polling: buttons follow their FreeCAD action's changed signal; camera/finish/Tasks follow pulse ticks
        self._by_act, self._watched = {}, set()
        from .. import pulse
        pulse.subscribe(self._tick)
        pulse.install(mw)
        area = mw.findChild(QtWidgets.QMdiArea)
        if area is not None:
            area.subWindowActivated.connect(self._view_changed)

    # ---- construction
    def _qa(self):
        for cmd in layouts.QUICK:
            self.tabrow.addWidget(self._small(cmd, icons.AMBER, "", icon_only=True))
        sep = QtWidgets.QFrame()
        sep.setFixedSize(1, 18)
        sep.setStyleSheet("background:#4A4A55;")
        self.tabrow.addSpacing(6)
        self.tabrow.addWidget(sep)
        self.tabrow.addSpacing(6)

    def _tip(self, cmd):
        info = (Gui.Command.get(cmd).getInfo() if Gui.Command.get(cmd) else None) or {}
        return info.get("toolTip", "") or info.get("menuText", cmd)

    def _bind(self, b, cmd):
        c = Gui.Command.get(cmd)
        acts = c.getAction() if c else []
        b._src = acts[0] if len(acts) == 1 else None
        b._cmd = cmd
        b.clicked.connect(lambda _=False, n=cmd: self._run(n))
        b.setToolTip(self._tip(cmd))
        self.buttons.append(b)
        s = b._src
        if s is not None and not CAMERA.get(cmd):
            self._by_act.setdefault(s, []).append(b)
            if s not in self._watched:
                self._watched.add(s)
                s.changed.connect(self._act_changed)
            self._mirror(b)

    def _run(self, n):
        # the camera commands are checkable and ignore a plain runCommand, so set the type on the view
        kind = CAMERA.get(n)
        if kind:
            try:
                Gui.ActiveDocument.ActiveView.setCameraType(kind)
                self.refresh()
                return
            except Exception:
                pass
        runner.note_command(n)
        Gui.runCommand(n)

    def _small(self, spec, accent, _unused=None, icon_only=False):
        cmd, label = _split(spec)
        b = QtWidgets.QToolButton()
        b.setIcon(icons.command_icon(cmd, accent, SMALL, label))
        b.setIconSize(QtCore.QSize(SMALL, SMALL))
        b.setFixedHeight(SMALL_H)
        if icon_only:
            b.setFixedWidth(SMALL + 10)
        else:
            b.setText(" " + label)
            b.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
            b.setMinimumWidth(_fm().horizontalAdvance(" " + label) + SMALL + 16)
        self._bind(b, cmd)
        return b

    def _large(self, spec, accent):
        cmd, label = _split(spec)
        b = QtWidgets.QToolButton()
        b.setIcon(icons.command_icon(cmd, accent, BIG, label))
        b.setIconSize(QtCore.QSize(BIG, BIG))
        b.setText(label)
        b.setToolButtonStyle(QtCore.Qt.ToolButtonTextUnderIcon)
        b.setFixedHeight(LARGE_H)
        b.setMinimumWidth(max(BIG + 14, _fm().horizontalAdvance(label) + 12))
        self._bind(b, cmd)
        return b

    def _menu_button(self, label, icon, items, accent, large):
        b = QtWidgets.QToolButton()
        b.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        px = BIG if large else SMALL
        b.setIcon(icon)
        b.setIconSize(QtCore.QSize(px, px))
        text = label + " ▾"
        b.setText(text if large else " " + text)
        m = QtWidgets.QMenu(b)
        for ic, text_, fn in items:
            a = m.addAction(ic, text_)
            a.triggered.connect(lambda _=False, f=fn: f())
        b.setMenu(m)
        fm = _fm()
        if large:
            b.setToolButtonStyle(QtCore.Qt.ToolButtonTextUnderIcon)
            b.setFixedHeight(LARGE_H)
            b.setMinimumWidth(max(BIG + 14, fm.horizontalAdvance(text) + 12))
        else:
            b.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
            b.setFixedHeight(SMALL_H)
            b.setMinimumWidth(fm.horizontalAdvance(" " + text) + SMALL + 16)
        return b

    def _group(self, spec, accent, large, allow=None):
        cmd, label = _split(spec)
        c = Gui.Command.get(cmd)
        acts = [a for a in (c.getAction() if c else []) if not allow or a.objectName() in allow]
        if not acts:
            # group actions exist only once their toolbar was built; fall back to known children
            kids = [k for k in GROUP_FALLBACK.get(cmd, []) if k in _cmds()]
            if not kids:
                return None
            items = [(icons.command_icon(k, accent, 16, k.split("_", 1)[-1]), Gui.Command.get(k).getInfo().get("menuText", k).replace("&", ""),
                      lambda n=k: (runner.note_command(n), Gui.runCommand(n))) for k in kids]
            b = self._menu_button(label, icons.command_icon(kids[0], accent, BIG if large else SMALL, label), items, accent, large)
            b.setToolTip(self._tip(cmd))
            return b
        items = [(icons.tinted(a.icon(), (cmd, a.text()), accent, 16, a.text()),
                  a.text().replace("&", "").lstrip("0123456789 "), a.trigger) for a in acts]
        icon = icons.command_icon(cmd, accent, BIG if large else SMALL, label)
        b = self._menu_button(label, icon, items, accent, large)
        b.setToolTip(self._tip(cmd))
        return b

    def _explicit(self, entry, accent, large):
        _, label, icon_cmd, kids = entry
        have = _cmds()
        items = []
        for k in kids:
            cmd, lab = _split(k)
            if cmd in have:
                items.append((icons.command_icon(cmd, accent, 16, lab), lab, lambda n=cmd: (runner.note_command(n), Gui.runCommand(n))))
        if not items:
            return None
        return self._menu_button(label, icons.command_icon(icon_cmd, accent, BIG if large else SMALL, label),
                                 items, accent, large)

    def _entry(self, e, accent, have):
        """Returns widget for a large entry or a list of widgets for a small stack."""
        def one(x, large):
            if isinstance(x, str):
                cmd, _ = _split(x)
                if cmd not in have:
                    self.missing.append(cmd)
                    return None
                return self._large(x, accent) if large else self._small(x, accent)
            if x[0] == "G":
                cmd = _split(x[1])[0]
                if cmd not in have:
                    self.missing.append(cmd)
                    return None
                return self._group(x[1], accent, large, x[2] if len(x) > 2 else None)
            return self._explicit(x, accent, large)
        if isinstance(e, list):
            ws = [w for w in (one(x, False) for x in e) if w]
            return ws
        w = one(e, True)
        return [w] if w else []

    def _panel(self, caption, accent, entries, have):
        f = QtWidgets.QFrame()
        f.setProperty("panel", True)
        v = QtWidgets.QVBoxLayout(f)
        v.setContentsMargins(3, 2, 3, 0)
        v.setSpacing(0)
        h = QtWidgets.QHBoxLayout()
        h.setSpacing(2)
        n = 0
        for e in entries:
            ws = self._entry(e, accent, have)
            if not ws:
                continue
            n += 1
            if isinstance(e, list):
                col = QtWidgets.QVBoxLayout()
                col.setSpacing(0)
                col.setContentsMargins(0, 0, 0, 0)
                for w in ws:
                    col.addWidget(w)
                col.addStretch(1)
                cw = QtWidgets.QWidget()
                cw.setFixedHeight(ROW_H)
                cw.setLayout(col)
                h.addWidget(cw)
            else:
                h.addWidget(ws[0])
        if not n:
            f.deleteLater()
            return None
        v.addLayout(h, 1)
        cap = QtWidgets.QLabel(caption)
        cap.setProperty("caption", True)
        cap.setAlignment(QtCore.Qt.AlignCenter)
        cap.setFixedHeight(16)
        v.addWidget(cap)
        return f

    def _finish_group(self):
        f = QtWidgets.QFrame()
        f.setProperty("panel", True)
        f.setStyleSheet("QFrame[panel=\"true\"]{border-left:1px solid #3F3F48;border-right:none;}")
        v = QtWidgets.QVBoxLayout(f)
        v.setContentsMargins(5, 2, 5, 0)
        v.setSpacing(0)
        col = QtWidgets.QVBoxLayout()
        col.setSpacing(0)
        self.fbtn = {}
        for key, text, fn in (("finish", "Finish", finish.finish), ("cancel", "Cancel", finish.cancel),
                              ("apply", "Apply", finish.apply)):
            b = QtWidgets.QToolButton()
            b.setText(" " + text)
            b.setIcon(self._glyph(key))
            b.setIconSize(QtCore.QSize(20, 20))
            b.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
            b.setFixedSize(96, SMALL_H)
            b.clicked.connect(lambda _=False, f_=fn: f_(self.mw))
            b.setEnabled(False)
            self.fbtn[key] = b
            col.addWidget(b)
        col.addStretch(1)
        cw = QtWidgets.QWidget()
        cw.setFixedHeight(ROW_H)
        cw.setLayout(col)
        v.addWidget(cw)
        cap = QtWidgets.QLabel("Finish")
        cap.setProperty("caption", True)
        cap.setAlignment(QtCore.Qt.AlignCenter)
        cap.setFixedHeight(16)
        v.addWidget(cap)
        return f

    def _glyph(self, key):
        col = {"finish": "#78C86E", "cancel": "#E06C6C", "apply": icons.BLUE}[key]
        pm = QtGui.QPixmap(32, 32)
        pm.fill(QtCore.Qt.transparent)
        p = QtGui.QPainter(pm)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setPen(QtGui.QPen(QtGui.QColor(col), 3, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
        if key == "finish":
            p.drawPolyline([QtCore.QPointF(6, 17), QtCore.QPointF(13, 24), QtCore.QPointF(26, 8)])
        elif key == "cancel":
            p.drawLine(8, 8, 24, 24)
            p.drawLine(24, 8, 8, 24)
        else:
            p.drawEllipse(QtCore.QRectF(7, 7, 18, 18))
            p.drawPoint(16, 16)
        p.end()
        pm.setDevicePixelRatio(2)
        return QtGui.QIcon(pm)

    # ---- layout switching
    def set_workbench(self, wb):
        have = _cmds()
        self.wb = wb
        self.missing, self.buttons, self._by_act = [], [], {}
        while self.tabrow.count():
            it = self.tabrow.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for b in list(self.group.buttons()):
            self.group.removeButton(b)
        old = self.scroll.takeWidget()
        if old:
            old.deleteLater()
        self.pages = {}
        try:
            from . import tidy
            tidy.request_hide()
        except Exception:
            pass
        self._qa()
        tabs = layouts.BY_WB.get(wb, layouts.OTHER)
        self.stack = QtWidgets.QStackedWidget()
        for name, accent, panels in tabs:
            if panels is layouts.VIEW[2]:
                pass
            page = QtWidgets.QWidget()
            h = QtWidgets.QHBoxLayout(page)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(0)
            for cap, acc, entries in panels:
                p = self._panel(cap, acc, entries, have)
                if p:
                    h.addWidget(p)
            h.addStretch(1)
            self.stack.addWidget(page)
            t = QtWidgets.QToolButton()
            t.setText(name)
            t.setCheckable(True)
            t.setProperty("tab", True)
            t.setFixedHeight(TAB_H)
            t.setStyleSheet("QToolButton[tab=\"true\"]:checked{color:%s;border:none;border-bottom:2px solid %s;background:transparent;}"
                            % (accent, accent))
            idx = self.stack.count() - 1
            t.clicked.connect(lambda _=False, i=idx: self._show(i))
            self.group.addButton(t)
            self.tabrow.addWidget(t)
        self.tabrow.addStretch(1)
        self.scroll.setWidget(self.stack)
        self.group.buttons()[0].setChecked(True)
        self._show(0)
        self.missing = sorted(set(self.missing))
        self.refresh()

    def _show(self, i):
        self.stack.setCurrentIndex(i)
        for k in range(self.stack.count()):
            w = self.stack.widget(k)
            w.setVisible(k == i)
        self.group.buttons()[i].setChecked(True) if i < len(self.group.buttons()) else None

    def tab_names(self):
        return [b.text() for b in self.group.buttons()]

    def select_tab(self, name):
        for i, b in enumerate(self.group.buttons()):
            if b.text() == name:
                self._show(i)

    # ---- state
    def _hook_actions(self):
        from .. import pulse  # any triggered QAction records its command for the prompt (on install + workbench switch)
        pulse.hook_actions(self.mw)

    def _camera(self):
        try:
            return Gui.ActiveDocument.ActiveView.getCameraType()
        except Exception:
            return None

    def stop(self):
        from .. import pulse
        pulse.unsubscribe(self._tick)

    def _act_changed(self):
        for b in self._by_act.get(self.sender(), ()):
            self._mirror(b)

    def _mirror(self, b):
        s = getattr(b, "_src", None)
        try:
            if s is not None:
                b.setEnabled(s.isEnabled())
                if s.isCheckable():
                    b.setCheckable(True)
                    b.setChecked(s.isChecked())
        except RuntimeError:
            pass

    def _cameras(self):
        cam = self._camera()
        if not cam:
            return
        for b in self.buttons:
            kind = CAMERA.get(getattr(b, "_cmd", ""))
            if kind:
                b.setCheckable(True)
                b.setChecked(cam == kind)

    def _view_changed(self, _w=None):
        QtCore.QTimer.singleShot(0, self._tick)

    def _tick(self, _busy=None):
        """Pulse tick (a command is active or just ended), view switch, workbench switch."""
        try:
            self._cameras()
            from . import tidy
            tidy.tick(self.window())
            en = self.fin.enabled()
            self.fbtn["finish"].setEnabled(en)
            self.fbtn["cancel"].setEnabled(en)
            self.fbtn["apply"].setEnabled(en and self.fin.can_apply())
        except RuntimeError:  # the ribbon was removed
            self.stop()

    def refresh(self):
        self._cameras()
        for b in self.buttons:
            if not CAMERA.get(getattr(b, "_cmd", "")):
                self._mirror(b)
        try:
            from . import tidy
            tidy.tick(self.window())
        except Exception:
            pass
        en = self.fin.enabled()
        self.fbtn["finish"].setEnabled(en)
        self.fbtn["cancel"].setEnabled(en)
        self.fbtn["apply"].setEnabled(en and self.fin.can_apply())
