import os
exec(open(os.path.expanduser("~/workarea/ai-cad/humantest/common.py")).read())
from PySide6 import QtWidgets, QtCore, QtGui
def go():
    from acadfeel import viewhook
    d = FreeCAD.newDocument("p"); FreeCADGui.activateWorkbench("DraftWorkbench"); import time
    [ (QtWidgets.QApplication.processEvents(), time.sleep(0.05)) for _ in range(10)]
    viewhook.install_active(); log("hooks", list(viewhook._hooks))
    gl = [x for x in MW.findChildren(QtWidgets.QWidget) if x.metaObject().className() == "Gui::View3DInventorViewer"][0]
    M = QtCore.Qt
    e = QtGui.QKeyEvent(QtCore.QEvent.KeyPress, M.Key_Space, M.ShiftModifier)
    log("key", e.key(), e.key() == M.Key_Space, e.modifiers(), bool(e.modifiers() & M.ShiftModifier), e.type())
    class F(QtCore.QObject):
        def eventFilter(s, o, ev):
            if ev.type() in (QtCore.QEvent.KeyPress, QtCore.QEvent.ShortcutOverride): log("saw", ev.type(), o.metaObject().className())
            return False
    viewhook.cycle = lambda: log("CYCLE CALLED")
    f = F(); QApp = QtWidgets.QApplication; QApp.instance().installEventFilter(f)
    log("send ->", QtWidgets.QApplication.sendEvent(gl, e), "cycle cmds", "Std_ClarifySelection" in FreeCADGui.listCommands())
    ready("p2")
QtCore.QTimer.singleShot(2500, go)
