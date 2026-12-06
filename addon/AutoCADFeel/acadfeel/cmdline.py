"""AutoCAD-style command line dock."""
import FreeCAD
from PySide import QtCore, QtGui, QtWidgets

import FreeCADGui as Gui

from . import aliases, appfilter, catalog, coords, fuzzy, mirrorcmd, offsetcmd, pan, prompts, pulse, runner


class Controller:
    """UI-free logic so it can be driven programmatically."""

    def __init__(self, say, on_pan=None, on_search=None):
        self.say = say
        self.on_pan = on_pan or (lambda: None)
        self.on_search = on_search or (lambda: None)
        self.last = None
        self.pending = None
        self.suggest = []
        self.history = []
        self.chain = None  # LINE / WALL: {"feature", "pt"} so each new segment starts where the last ended
        self.question = None  # a Yes/No asked after a command (MIRROR erase source)

    def end_chain(self):
        if self.chain:
            runner.set_continue(self.chain["feature"], False)
        self.chain = None

    def _track_point(self, t):
        p = coords.parse(t)
        if not self.chain or p is None or len(p[1]) < 2:
            return
        if self.chain.get("copy"):
            self._copy_base()
            return
        rel, v = p
        base = self.chain["pt"] or (0.0, 0.0)
        self.chain["pt"] = (base[0] + v[0], base[1] + v[1]) if rel else (v[0], v[1])
        self.chain["fed"] = False

    def submit(self, text):
        t = (text or "").strip()
        if isinstance(self.pending, tuple) and self.pending[0] == "mirror":
            return self._mirror_answer(t)
        if not t:
            if prompts.active():
                self.say("*Finish*")
                self.end_chain()  # Enter ends LINE/WALL, as in AutoCAD
                return "finish" if prompts.finish() else None
            return self._repeat()
        self.history.append(t)
        return self._dispatch(t)

    def _repeat(self):
        if not self.last:
            self.say("No previous command. Type an alias (L, PL, C, M ...) or HELP.")
            return None
        self.say("Command: %s" % self.last)
        return self._dispatch(self.last, remember=False)

    def _dispatch(self, t, remember=True):
        if self.pending == "zoom":
            self.pending = None
            if runner.zoom(t):
                return "zoom " + t
            self.say("Unknown zoom option '%s'. Use E, A, W or S." % t)
            return None
        if isinstance(self.pending, tuple) and self.pending[0] == "mirror":
            return self._mirror_answer(t)
        if self.suggest and t.isdigit() and 1 <= int(t) <= len(self.suggest):
            name = self.suggest[int(t) - 1][0]
            self.suggest = []
            return self._run(name, "cmd", t, remember=False)
        bar = getattr(Gui, "draftToolBar", None)
        tv = getattr(bar, "textValue", None)
        try:
            text_wanted = tv is not None and tv.isVisible() and getattr(bar, "sourceCmd", None)
        except RuntimeError:  # Draft rebuilt its panel; the old text box is gone
            text_wanted = False
        if text_wanted:
            tv.setPlainText(t)  # TEXT waits for its words: the typed line is the text
            bar.sendText()
            return "text"
        try:
            done = offsetcmd.handle(t)
        except ValueError as ex:
            self.say("Input rejected: %s" % ex)
            return None
        if done:
            self.say("Input: " + done)
            return done
        opt = prompts.run_option(t)
        if opt:
            self.say("Option: " + t)
            return opt
        try:
            done = coords.send(t)
            if not done and (coords.looks_numeric(t) or t.startswith("@")):
                done = prompts.send_value(t)
        except Exception as ex:
            self.say("Input rejected: %s" % ex)
            return None
        if done:
            self.say("Input: " + done)
            if done.startswith("point"):
                self._track_point(t)
            return done
        parts = t.upper().split()
        key = parts[0]
        if key in aliases.ALIASES:
            kind, target, label = aliases.ALIASES[key]
            if kind == "fn" and target == "zoom" and len(parts) > 1:
                return self._dispatch(parts[1])
            return self._run(target, kind, key, label, remember)
        if len(parts) == 1 and len(key) == 2 and key[0] == "Z" and key[1] in aliases.ZOOM_OPTIONS:
            runner.zoom(key[1])
            return "zoom"
        if not prompts.active() and (coords.looks_numeric(t) or t.startswith("@")):
            self.say("No command is waiting for a point. Start one first (L, PL, REC, WA ...), then type %s." % t)
            return None
        names = {e[0] for e in catalog.entries()}
        if t in names:
            return self._run(t, "cmd", t, remember=True)
        return self._fuzzy(t)

    def _run(self, target, kind, key, label="", remember=True):
        if kind == "fn":
            return self._fn(target, key, remember)
        self.end_chain()
        self.pending = self.question = None
        if target == "Arch_Wall" and not _wall_bases(Gui.Selection.getSelection()):
            Gui.Selection.clearSelection()  # dimensions/texts selected: draw a new wall instead of a 0 mm one
        try:
            runner.cancel_active(clear_selection=False)
            runner.run_command(target, copy=True if kind == "copy" else (False if target in COPY_AWARE else None))
        except KeyError:
            self.say("Command %s is not available in this FreeCAD." % target)
            return None
        if target in CHAIN:
            self.chain = {"feature": CHAIN[target], "pt": None, "fed": False}
            runner.set_continue(CHAIN[target], True)
        elif kind == "copy" and target == "Draft_Move":
            # AutoCAD COPY: one base point, then a copy per destination until Enter / Esc
            self.chain = {"feature": "Move", "pt": None, "fed": False, "copy": True, "sel": None}
            runner.set_continue("Move", True)
        elif target == "Draft_Mirror":
            mirrorcmd.hook(self._mirror_points)
        if remember:
            self.last = key
        self.say("%s  ->  %s" % (label or key, target))
        return target

    def _copy_base(self):
        # first point of a COPY = its base point; remember it and the source objects for every repeat
        c, cmd = self.chain, runner.active_draft_command()
        if c["pt"] is not None or getattr(cmd, "featureName", None) != "Move" or not getattr(cmd, "node", None):
            return
        c["pt"] = tuple(cmd.node[0])
        c["sel"] = [(s.DocumentName, s.ObjectName, list(s.SubElementNames)) for s in (cmd.selection or [])]

    def _feed_copy(self, cur):
        c, cmd = self.chain, runner.active_draft_command()
        if getattr(cmd, "featureName", None) != "Move":
            return False
        if c["pt"] is None:
            self._copy_base()  # base point was clicked
            return False
        if "base point" not in (cur.get("text") or "").lower() or getattr(cmd, "node", None):
            return False
        # Draft selected the new copy; copy the originals again from the same base point
        Gui.Selection.clearSelection()
        for doc, name, subs in c["sel"] or []:
            for sub in subs or [""]:
                Gui.Selection.addSelection(doc, name, sub)
        cmd.selection = Gui.Selection.getSelectionEx("", 0)
        Gui.doCommand('selection = FreeCADGui.Selection.getSelectionEx("", 0)')
        return bool(coords.send("%.6f,%.6f,%.6f" % c["pt"]))

    def _mirror_points(self, names, p1, p2, axis):
        self.pending = ("mirror", names, p1, p2, axis)
        self.question = mirrorcmd.QUESTION
        self.say(self.question + ":")

    def _mirror_answer(self, t):
        erase = mirrorcmd.answer(t)
        if erase is None:
            self.say("Type Y or N (Enter = No). " + mirrorcmd.QUESTION + ":")
            return None
        _k, names, p1, p2, axis = self.pending
        self.pending = self.question = None
        doc = FreeCAD.ActiveDocument
        try:
            made, skipped = mirrorcmd.apply(doc, names, p1, p2, axis, erase)
        except Exception as ex:
            self.say("Mirror failed: %s" % ex)
            return None
        Gui.Selection.clearSelection()
        for o in made:
            Gui.Selection.addSelection(o)
        self.say("Mirror: %d object(s) made, source %s%s" % (
            len(made), "erased" if erase else "kept", ("; skipped (no shape): " + ", ".join(skipped)) if skipped else ""))
        return "mirror"

    def feed_chain(self, cur):
        """A chained LINE/WALL restarted and asks for its first point: give it the last end point."""
        c = self.chain
        if c and c.get("copy") and cur is not None:
            return self._feed_copy(cur)
        if not c or c["pt"] is None or c.get("fed") or cur is None:
            return False
        text = (cur.get("text") or "").lower()
        if "first point" not in text and "start point" not in text:
            return False
        c["fed"] = True
        done = coords.send("%r,%r" % c["pt"])
        if done:
            self.say("  (continues from %.0f,%.0f mm)" % c["pt"])
        return bool(done)

    def _fn(self, target, key, remember):
        if remember:
            self.last = key
        if target == "zoom":
            self.pending = "zoom"
            self.say("Zoom [E=extents, A=all, W=window, S=selection]:")
        elif target == "pan":
            self.on_pan()
            self.say("Pan: drag with the left mouse button. Esc or P to leave.")
        elif target == "search":
            self.on_search()
        elif target == "help":
            self.say("Aliases: " + ", ".join(sorted(k for k in aliases.ALIASES if len(k) <= 3)))
        return target

    def _fuzzy(self, t):
        found = fuzzy.rank(t, catalog.entries(), limit=5)
        self.suggest = found
        if not found:
            self.say("Unknown command '%s'. Try HELP or Ctrl+K." % t)
            return None
        self.say("Unknown '%s'. Did you mean (type the number):" % t)
        for i, (name, menu, _tip, sc) in enumerate(found, 1):
            self.say("  %d  %s  [%s]%s" % (i, menu or name, name, ("  " + sc) if sc else ""))
        return None


def _wall_bases(sel):
    """Selected objects a wall can be built on (lines, sketches, faces, solids); annotations don't count."""
    ok = []
    for o in sel:
        shape = getattr(o, "Shape", None)
        if shape is not None and not shape.isNull() and (shape.Edges or shape.Faces) and "Dimension" not in o.TypeId \
                and not o.Name.startswith(("Dimension", "Text", "Label")):
            ok.append(o)
    return ok


COPY_AWARE = {"Draft_Move", "Draft_Rotate", "Draft_Scale", "Draft_Mirror"}
CHAIN = {"Draft_Line": "Line", "Arch_Wall": "Wall"}  # command -> Draft ContinueMode feature name


def _in_tasks(w):
    while w is not None:
        if isinstance(w, QtWidgets.QDockWidget):
            return w.windowTitle() == "Tasks"
        w = w.parentWidget()
    return False


def _is_view(w):
    while w is not None:
        if w.metaObject().className() == "Gui::View3DInventorViewer":
            return True
        w = w.parentWidget()
    return False


class CommandLine(QtWidgets.QDockWidget):
    DEFAULT_PLACEHOLDER = "Command: type an alias (L, PL, C, REC, M, CO, RO, TR, E ...) and press Enter"

    def __init__(self, parent):
        super().__init__("Command", parent)
        self.setObjectName("AutoCADFeelCommandLine")
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(300)
        self.log.setFixedHeight(64)
        self.edit = QtWidgets.QLineEdit()
        self.edit.setPlaceholderText(self.DEFAULT_PLACEHOLDER)
        box = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(box)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(2)
        lay.addWidget(self.log)
        lay.addWidget(self.edit)
        self.setWidget(box)
        from . import search
        self.ctrl = Controller(self.say, on_pan=pan.toggle, on_search=search.show)
        self._hist_pos = None
        self.edit.returnPressed.connect(self._enter)
        self.edit.installEventFilter(self)
        self._setup_completer()
        self._sig = None
        # the prompt follows the running command: polled on pulse ticks, which run only while a command is active
        pulse.subscribe(self._pulse)
        pulse.install(parent)
        prompts.start_tracking()
        self._sticky = False
        self._last_press = (None, 0.0)
        app = QtWidgets.QApplication.instance()
        app.focusChanged.connect(self._focus_changed)
        E = QtCore.QEvent
        appfilter.add((E.MouseButtonPress, E.KeyPress, E.ShortcutOverride), self.eventFilter)
        self.say("AutoCAD feel command line ready. Type HELP for aliases, Ctrl+K to search all commands.")

    def _setup_completer(self):
        self._rows = {}
        self._model = QtCore.QStringListModel(self)
        self.comp = QtWidgets.QCompleter(self._model, self)
        self.comp.setCompletionMode(QtWidgets.QCompleter.UnfilteredPopupCompletion)
        self.comp.setCaseSensitivity(QtCore.Qt.CaseInsensitive)
        self.comp.setMaxVisibleItems(10)
        self.edit.setCompleter(self.comp)
        self.edit.textEdited.connect(self._update_completer)
        self.comp.activated[str].connect(self._picked)

    def _update_completer(self, text):
        t = text.strip()
        rows = []
        busy = prompts.active() in ("draft", "point", "dialog")
        if t and not busy and not (coords.looks_numeric(t) or t[0] in "@0123456789-.") and not self.ctrl.pending:
            rows = catalog.complete(t, limit=10)
        self._rows = {catalog.label(n, m, sc, al): (n, al) for n, m, _t, sc, al in rows}
        self._model.setStringList(list(self._rows))
        if rows:
            self.comp.complete()

    def _picked(self, label):
        name, al = self._rows.get(label, (None, []))
        if name is None:
            return
        typed = self.edit.text().strip()
        # Enter while the popup is open must run what was typed (or the picked item) — never wait for a 2nd Enter
        pick = typed if typed.upper() in aliases.ALIASES else (al[0] if al else name)

        import time
        if time.time() - getattr(self, "_popup_enter_at", 0.0) < 1.0:
            return  # Enter on the popup already ran it (keyboard path); a mouse pick runs it here
        def go():
            self.comp.popup().hide()
            self.edit.setText(pick)
            self._enter()
        QtCore.QTimer.singleShot(0, go)

    def prompt_text(self):
        return prompts.LAST["text"]

    def _pulse(self, _busy):
        try:
            self.poll_prompt()
        except RuntimeError:  # the dock was deleted
            pulse.unsubscribe(self._pulse)

    def poll_prompt(self):
        try:
            offsetcmd.tick()
            mirrorcmd.unhook()
            cur = prompts.current()
        except Exception:
            cur = None
        q = self.ctrl.question
        sig = (None if cur is None else (cur["title"], cur["text"], cur["options"]), q)
        if sig == self._sig:
            return
        self._sig = sig
        text = prompts.format_prompt(cur) if cur else (q + ":" if q else "")
        prompts.LAST["text"] = text
        self.edit.setPlaceholderText(text or self.DEFAULT_PLACEHOLDER)
        if cur:
            self.say(text)
            hint = prompts.keys_hint(cur)
            if hint:
                self.say("  " + hint)
            QtCore.QTimer.singleShot(0, lambda c=cur: self.ctrl.feed_chain(c))
        elif self.ctrl.chain and not prompts.active():
            QtCore.QTimer.singleShot(400, self._chain_gone)

    def _chain_gone(self):
        # the chained command ended some other way (closed, finished from the panel): stop continuing it
        if self.ctrl.chain and not prompts.active():
            self.ctrl.end_chain()

    def say(self, text):
        self.log.appendPlainText(text)

    def run(self, text):
        self.say("> " + text if text else "> (repeat)")
        try:
            return self.ctrl.submit(text)
        except Exception as ex:
            import traceback
            self.say("Error: %s" % ex)
            FreeCAD.Console.PrintError(traceback.format_exc())
            return None
        finally:
            pulse.kick()

    def _focus_changed(self, old, new):
        # AutoCAD keeps typing in the command line for the whole command; Draft's Tasks fields steal focus
        if new is None or new is self.edit:
            return
        import time
        w, t = self._last_press
        try:
            clicked = w is not None and (w is new or new.isAncestorOf(w) or w.isAncestorOf(new)) and time.time() - t < 0.5
        except RuntimeError:  # the clicked widget was deleted (e.g. a closed dialog's button)
            self._last_press = (None, 0.0)
            clicked = False
        if clicked:
            self._sticky = False
            return
        if self._sticky and prompts.active() in ("draft", "point") and _in_tasks(new):
            QtCore.QTimer.singleShot(0, self.edit.setFocus)

    def _enter(self):
        import time
        self._sticky = True
        text = self.edit.text()
        last_t, last_txt = getattr(self, "_last_enter", (0.0, None))
        # popup, completer and returnPressed can all fire for ONE key press; run it once
        if time.time() - last_t < 0.4 and (text.strip() in ("", last_txt)):
            self.edit.clear()
            return
        self._last_enter = (time.time(), text.strip())
        self.edit.clear()
        self._hist_pos = None
        self.run(text)

    def focus(self):
        self.show()
        self.edit.setFocus()
        self.edit.selectAll()

    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.MouseButtonPress and isinstance(obj, QtWidgets.QWidget):
            import time
            self._last_press = (obj, time.time())
            if obj is not self.edit and not _is_view(obj):
                self._sticky = obj is self.edit
            return False
        if ev.type() == QtCore.QEvent.KeyPress and obj is self.comp.popup():
            k = ev.key()
            if k in (QtCore.Qt.Key_Up, QtCore.Qt.Key_Down):
                self._nav = True
                return False
            if k in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter, QtCore.Qt.Key_Space):
                # Enter runs what was typed; a suggestion only wins if the user arrowed to it
                text = self.edit.text().strip()
                idx = self.comp.popup().currentIndex()
                if getattr(self, "_nav", False) and idx.isValid():
                    name, al = self._rows.get(idx.data(), (None, []))
                    text = (al[0] if al else name) or text
                self._nav = False
                self.comp.popup().hide()
                self.edit.setText(text)
                import time
                self._popup_enter_at = time.time()
                QtCore.QTimer.singleShot(0, self._enter)  # run after this key event, not inside it
                return True
        if (ev.type() == QtCore.QEvent.KeyPress and ev.key() == QtCore.Qt.Key_Escape and obj is not self.edit
                and self._esc_anywhere(obj)):
            return True
        if ev.type() in (QtCore.QEvent.KeyPress, QtCore.QEvent.ShortcutOverride) and obj is not self.edit and self._type_anywhere(obj, ev):
            return True
        if obj is self.edit and ev.type() == QtCore.QEvent.KeyPress and self._app_shortcut(ev):
            return True
        if obj is self.edit and ev.type() == QtCore.QEvent.KeyPress:
            k, txt = ev.key(), self.edit.text()
            if k == QtCore.Qt.Key_Space and (not txt.strip() or self._is_alias(txt)):
                self._enter()
                return True
            if k == QtCore.Qt.Key_Escape:
                self.edit.clear()
                self.ctrl.end_chain()
                self.ctrl.pending = self.ctrl.question = None
                pan.set_on(False)
                runner.cancel_active()
                self.say("*Cancel*")
                return True
            if k in (QtCore.Qt.Key_Up, QtCore.Qt.Key_Down):
                self._history(-1 if k == QtCore.Qt.Key_Up else 1)
                return True
        return super().eventFilter(obj, ev)

    def _app_shortcut(self, ev):
        """The command line lives in its own window, so the main window's Cmd+N/S/O/Z shortcuts never fire
        while it has focus: run the matching main-window action ourselves. Text-editing chords stay here."""
        mods = ev.modifiers() & (QtCore.Qt.ControlModifier | QtCore.Qt.MetaModifier | QtCore.Qt.AltModifier)
        if not mods or ev.key() in (QtCore.Qt.Key_A, QtCore.Qt.Key_C, QtCore.Qt.Key_V, QtCore.Qt.Key_X,
                                    QtCore.Qt.Key_Left, QtCore.Qt.Key_Right, QtCore.Qt.Key_Backspace):
            return False
        seq = QtGui.QKeySequence(ev.keyCombination())
        mw = Gui.getMainWindow()
        for a in mw.findChildren(QtGui.QAction):
            if a.isEnabled() and any(s.matches(seq) == QtGui.QKeySequence.ExactMatch for s in a.shortcuts()):
                QtCore.QTimer.singleShot(0, a.trigger)
                return True
        return False

    def _esc_anywhere(self, obj):
        # AutoCAD: Esc cancels the running command wherever the focus is (tree, panels, ribbon)
        from . import prefs
        if not prefs.is_active() or not isinstance(obj, QtWidgets.QWidget) or _is_view(obj):
            return False
        app = QtWidgets.QApplication
        if app.activePopupWidget() is not None or app.activeModalWidget() is not None or obj.window() is not self.window():
            return False
        if prompts.active() is None:
            return False
        from .ribbon import finish
        self.ctrl.end_chain()
        finish.cancel(self.window())
        self.say("*Cancel*")
        return True

    def _type_anywhere(self, obj, ev):
        # AutoCAD: letters/numbers typed over the drawing go to the command line, not FreeCAD's view shortcuts
        from . import prefs
        t = ev.text()
        mods = ev.modifiers() & (QtCore.Qt.ControlModifier | QtCore.Qt.AltModifier | QtCore.Qt.MetaModifier)
        if mods or not t or not (t.isalnum() or t in "@,.-"):
            return False
        if not isinstance(obj, QtWidgets.QWidget) or not _is_view(obj) or not prefs.is_active():
            return False
        if ev.type() == QtCore.QEvent.ShortcutOverride:
            ev.accept()
            return True
        self.show()
        self.edit.setFocus()
        self.edit.insert(t)
        self._sticky = True
        return True

    def _is_alias(self, txt):
        t = txt.strip().upper()
        return " " not in t and t in aliases.ALIASES

    def _history(self, step):
        h = self.ctrl.history
        if not h:
            return
        pos = len(h) if self._hist_pos is None else self._hist_pos
        pos = max(0, min(len(h), pos + step))
        self._hist_pos = pos
        self.edit.setText(h[pos] if pos < len(h) else "")
