import os, sys, traceback, json
exec(open(os.path.expanduser("~/workarea/ai-cad/humantest/common.py")).read())
FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/BIM").SetBool("FirstTime", False)
sys.path.insert(0, os.path.expanduser("~/workarea/ai-cad/addon/AutoCADFeel"))
SC = os.path.expanduser("~/workarea/ai-cad/addon/screens/")
os.makedirs(SC, exist_ok=True)
from PySide import QtWidgets
from PySide6 import QtTest
G = FreeCADGui
R = {}
steps = []
def step(f): steps.append(f); return f
def run():
    if not steps: return
    f = steps.pop(0)
    try: f()
    except Exception: log("ERR", f.__name__, traceback.format_exc())
    QtCore.QTimer.singleShot(getattr(f, "wait", 800), run)
def shot(name):
    G.updateGui(); MW.grab().save(SC + "keys_%s.png" % name)
def dump():
    from acadfeel import prefs, keys
    P = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Shortcut")
    return {"prefs": {"%s/%s" % (g, n): prefs._get(g, n, k) for g, n, k, _ in prefs.PRESET + prefs.EXTRA},
            "shortcut_params": sorted([c[1], c[2]] for c in P.GetContents() or []),
            "sc": keys.snapshot(), "own_saved": FreeCAD.ParamGet(prefs.OWN).GetString("Saved")[:20], "keys_saved": FreeCAD.ParamGet(prefs.OWN).GetString("KeysSaved")[:20]}
def view():
    for w in MW.findChildren(QtWidgets.QWidget):
        if "View3DInventor" in w.metaObject().className(): return w
def L(k, v): log("R", k, json.dumps(v, default=str)); R[k] = v

@step
def s_load():
    MW.showMaximized(); MW.resize(1496, 900); FreeCAD.newDocument("k")
    [ (G.activateWorkbench(w), G.updateGui()) for w in ("DraftWorkbench","BIMWorkbench","CAMWorkbench","PartDesignWorkbench","DraftWorkbench","BIMWorkbench")]
    L("dump_before", dump())
    from acadfeel import bootstrap
    L("cmdline_exists", bootstrap.cmdline() is not None)
    L("missing_targets", __import__("acadfeel.aliases", fromlist=["x"]).check_targets(set(G.listCommands())))
s_load.wait = 1500

@step
def s_apply():
    from acadfeel import prefs, keys, statusbar, ribbon, viewhook, state
    prefs.apply(); state.put("WindowSelect", True); viewhook.set_enabled(True)
    keys.install(MW); statusbar.install(MW); ribbon.install(MW)
    L("dump_applied", dump())
s_apply.wait = 1500

@step
def s_shot_apply():
    shot("applied_bim")
    from acadfeel import statusbar, keys
    L("toggles", statusbar.toggle_states())
    sb = MW.statusBar()
    L("sb_texts", [(type(w).__name__, w.objectName()) for w in sb.children() if isinstance(w, QtWidgets.QWidget)])
    L("sb_has_workbench_tb", MW.statusBar().findChild(QtWidgets.QToolBar, "Workbench") is not None)
    L("sb_has_tray", MW.statusBar().findChild(QtWidgets.QToolBar, "Draft tray") is not None)
    L("toolbar_rows_visible", sorted(t.objectName() for t in MW.findChildren(QtWidgets.QToolBar) if t.isVisible() and t.parent() is MW))
    L("keys_log", keys._s["log"])
    L("actions", {a.objectName(): a.shortcut().toString() for a in MW.actions() if a.objectName().startswith("ACADFeel_K")})
    L("watchers_boxes", len(prompts_boxes()))
def prompts_boxes():
    from acadfeel import prompts
    p = prompts.task_panel()
    return [] if p is None else [w for w in p.findChildren(QtWidgets.QWidget) if w.metaObject().className() == "Gui::TaskView::TaskBox"]

def cl():
    from acadfeel import bootstrap
    return bootstrap.cmdline()
def type_(text):
    c = cl(); c.edit.setText(text); c.edit.returnPressed.emit(); G.updateGui(); c.poll_prompt()
def prompt(): 
    c = cl(); c.poll_prompt(); return c.edit.placeholderText()

@step
def s_line():
    c = cl(); G.activateWorkbench("DraftWorkbench"); G.updateGui()
    type_("L"); L("p_line_first", prompt()); L("echo_text", __import__("acadfeel.prompts", fromlist=["x"]).LAST["text"])
    type_("0,0"); L("p_line_next", prompt()); type_("1,0"); L("p_line_next2", prompt())
    type_("r"); L("opt_relative_checked", G.draftToolBar.isRelative.isChecked())
    type_("@10,5"); L("p_after_pt", prompt())
    type_("@3,20"); L("nodes_before_undo", len(FreeCAD.activeDraftCommand.node)); type_("u"); L("after_undo_nodes", len(FreeCAD.activeDraftCommand.node))
    shot("line_running")
    type_(""); G.updateGui()
    L("after_enter_active", FreeCAD.activeDraftCommand is not None)
    L("log_tail", c.log.toPlainText().splitlines()[-14:])
s_line.wait = 1000

@step
def s_misc():
    c = cl()
    type_("L"); type_("5,5"); L("p_esc_before", prompt())
    ev = QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Escape, QtCore.Qt.NoModifier)
    QtWidgets.QApplication.sendEvent(c.edit, ev); G.updateGui()
    L("esc_cancels", FreeCAD.activeDraftCommand is None)
    type_("WA"); L("p_wall", prompt()); L("wall_boxes_dialog", [G.Control.activeDialog(), FreeCAD.activeDraftCommand is not None, __import__("acadfeel.prompts", fromlist=["x"]).active()])
    type_("w"); L("focus_after_w", [type(QtWidgets.QApplication.focusWidget()).__name__])
    shot("wall_running")
    type_("")  # finish
    type_("DR"); L("p_door", prompt()); 
    ev = QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Escape, QtCore.Qt.NoModifier); QtWidgets.QApplication.sendEvent(c.edit, ev)
    type_("COL"); L("p_col", prompt()); QtWidgets.QApplication.sendEvent(c.edit, QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Escape, QtCore.Qt.NoModifier))
    c.edit.setText("l"); c._update_completer("l"); L("completer_l", list(c._rows)[:8])
    c._update_completer("wal"); L("completer_wal", list(c._rows)[:5])
    c._update_completer("recta"); L("completer_recta", list(c._rows)[:5])
    c.edit.clear()
    from acadfeel import catalog
    L("cat_complete_pad", [catalog.label(n, m, sc, al) for n, m, t, sc, al in catalog.complete("pad", 4)])
s_misc.wait = 1200

@step
def s_keys():
    from acadfeel import pan, keys
    v = view(); L("view_found", v is not None); v.setFocus(); G.updateGui()
    L("focus_in_view", keys._in_view(QtWidgets.QApplication.focusWidget()))
    L("sc_togglevis", G.Command.get("Std_ToggleVisibility").getShortcut()); L("sc_stepover", G.Command.get("Std_MacroStepOver").getShortcut()); L("sc_dispmode", G.Command.get("Draft_ToggleDisplayMode").getShortcut()); L("sc_panels", G.Command.get("BIM_TogglePanels").getShortcut())
    pan.set_on(True)
    QtTest.QTest.keyClick(v, QtCore.Qt.Key_Escape); G.updateGui(); L("pan_off_after_esc", not pan.is_on())
    c = cl(); type_("L"); type_("0,0"); 
    # Space in view repeats = finishes the running tool
    v.setFocus(); QtTest.QTest.keyClick(v, QtCore.Qt.Key_Space); 
def _space2():
    L("space_finished_line", FreeCAD.activeDraftCommand is None)
    c = cl(); v = view(); v.setFocus()
    QtTest.QTest.keyClick(v, QtCore.Qt.Key_Space); 
def _space3():
    L("space_repeated_line", FreeCAD.activeDraftCommand is not None); 
    cl().ctrl.pending = None
    from acadfeel import runner; runner.cancel_active()
steps.append(_space2); _space2.wait = 800; steps.append(_space3); _space3.wait = 800
@step
def s_fkeys():
    from acadfeel import statusbar, keys
    MW.activateWindow(); MW.raise_(); G.updateGui(); L('active_window', QtWidgets.QApplication.activeWindow() is MW)
    v = view(); v.setFocus()
    res = {}
    for name, k in (("SNAP", QtCore.Qt.Key_F3), ("GRID", QtCore.Qt.Key_F7), ("ORTHO", QtCore.Qt.Key_F8), ("POLAR", QtCore.Qt.Key_F10)):
        b0 = statusbar.toggle_states()[name]
        QtTest.QTest.keyClick(v, k); G.updateGui(); statusbar.sync()
        b1 = statusbar.toggle_states()[name]; btn = statusbar._s["btns"][name].isChecked()
        QtTest.QTest.keyClick(v, k); G.updateGui()
        res[name] = [b0, b1, btn, statusbar.toggle_states()[name]]
    L("fkeys_before_pressed_button_after", res)
    for name in ("SNAP", "ORTHO", "POLAR", "GRID"):
        b0 = statusbar.toggle_states()[name]; statusbar._s["btns"][name].click(); G.updateGui(); b1 = statusbar.toggle_states()[name]
        statusbar._s["btns"][name].click(); G.updateGui(); res["click_" + name] = [b0, b1, statusbar.toggle_states()[name]]
    L("button_clicks", {k: v_ for k, v_ in res.items() if k.startswith("click_")})
    QtTest.QTest.keyClick(v, QtCore.Qt.Key_F12); G.updateGui(); L("f12_log", cl().log.toPlainText().splitlines()[-1])
    pv0 = keys.property_view_visible(MW)
    QtTest.QTest.keyClick(v, QtCore.Qt.Key_1, QtCore.Qt.ControlModifier); G.updateGui(); pv1 = keys.property_view_visible(MW)
    shot("ctrl1_property_hidden")
    QtTest.QTest.keyClick(v, QtCore.Qt.Key_1, QtCore.Qt.ControlModifier); G.updateGui(); pv2 = keys.property_view_visible(MW)
    L("ctrl1", [pv0, pv1, pv2])
    QtTest.QTest.keyClick(v, QtCore.Qt.Key_0, QtCore.Qt.ControlModifier); G.updateGui()
    docks = [d.objectName() for d in MW.findChildren(QtWidgets.QDockWidget) if d.isVisible()]
    shot("ctrl0_clean")
    L("ctrl0_visible_docks_after", docks); L("ctrl0_clean_on", keys.clean_on())
    QtTest.QTest.keyClick(v, QtCore.Qt.Key_0, QtCore.Qt.ControlModifier); G.updateGui()
    L("ctrl0_restored_docks", [d.objectName() for d in MW.findChildren(QtWidgets.QDockWidget) if d.isVisible()])
s_fkeys.wait = 1000

@step
def s_sel():
    from acadfeel import statusbar
    import Draft
    from FreeCAD import Vector as V
    d = FreeCAD.ActiveDocument
    a = Draft.make_line(V(0,0,0), V(10,0,0)); b = Draft.make_line(V(0,5,0), V(10,5,0)); c = Draft.make_line(V(0,9,0), V(10,9,0)); d.recompute()
    G.Selection.addSelection(a); G.Selection.addSelection(b); G.Selection.addSelection(c); statusbar.sync()
    L("count_text", statusbar._s["count"].text()); L("sel_btn", statusbar._s["btns"]["SEL"].isChecked())
    G.Selection.clearSelection()
    G.runCommand("Std_ViewTop") if False else None
    shot("statusbar_selection")
    statusbar._s["btns"]["SEL"].click(); from acadfeel import viewhook; L("sel_btn_click_off", viewhook.enabled()); statusbar._s["btns"]["SEL"].click(); L("sel_btn_click_on", viewhook.enabled())
s_sel.wait = 1000

@step
def s_restore():
    from acadfeel import prefs, keys, statusbar, ribbon, viewhook, state
    statusbar.uninstall(MW); keys.uninstall(MW); prefs.restore(); ribbon.uninstall(MW); state.put("WindowSelect", False); viewhook.set_enabled(False)
    G.updateGui()
s_restore.wait = 1500

@step
def s_after():
    L("dump_after", dump())
    b, a = R["dump_before"], R["dump_after"]
    L("RESTORE_EQUAL", {k: b[k] == a[k] for k in ("prefs", "shortcut_params", "sc")})
    L("RESTORE_EQUAL_ALL", all(b[k] == a[k] for k in ("prefs", "shortcut_params", "sc")))
    L("toolbars_back", sorted(t.objectName() for t in MW.findChildren(QtWidgets.QToolBar) if t.isVisible() and t.parent() is MW))
    shot("restored")
    json.dump(R, open(os.path.expanduser("~/workarea/ai-cad/addon/keys_work/keys_gui.json"), "w"), indent=1, default=str)
    log("READY2 done")

def go():
    run()
QtCore.QTimer.singleShot(5000, go)
log("READY")
