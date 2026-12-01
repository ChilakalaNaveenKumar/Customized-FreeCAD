"""AutoCAD-style command line dock."""
from PySide import QtCore, QtGui, QtWidgets

import FreeCADGui as Gui

from . import aliases, catalog, coords, fuzzy, pan, prompts, runner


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

    def submit(self, text):
        t = (text or "").strip()
        if not t:
            if prompts.active():
                self.say("*Finish*")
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
        if self.suggest and t.isdigit() and 1 <= int(t) <= len(self.suggest):
            name = self.suggest[int(t) - 1][0]
            self.suggest = []
            return self._run(name, "cmd", t, remember=False)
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
        names = {e[0] for e in catalog.entries()}
        if t in names:
            return self._run(t, "cmd", t, remember=True)
        return self._fuzzy(t)

    def _run(self, target, kind, key, label="", remember=True):
        if kind == "fn":
            return self._fn(target, key, remember)
        try:
            runner.cancel_active(clear_selection=False)
            runner.run_command(target, copy=True if kind == "copy" else (False if target in COPY_AWARE else None))
        except KeyError:
            self.say("Command %s is not available in this FreeCAD." % target)
            return None
        if remember:
            self.last = key
        self.say("%s  ->  %s" % (label or key, target))
        return target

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


COPY_AWARE = {"Draft_Move", "Draft_Rotate", "Draft_Scale", "Draft_Mirror"}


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
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self.poll_prompt)
        self._timer.start(200)
        prompts.start_tracking()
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
        if t and not (coords.looks_numeric(t) or t[0] in "@0123456789-.") and not self.ctrl.pending:
            rows = catalog.complete(t, limit=10)
        self._rows = {catalog.label(n, m, sc, al): (n, al) for n, m, _t, sc, al in rows}
        self._model.setStringList(list(self._rows))
        if rows:
            self.comp.complete()

    def _picked(self, label):
        name, al = self._rows.get(label, (None, []))
        if name is None:
            return
        QtCore.QTimer.singleShot(0, lambda: self.edit.setText(al[0] if al else name))

    def prompt_text(self):
        return prompts.LAST["text"]

    def poll_prompt(self):
        try:
            cur = prompts.current()
        except Exception:
            cur = None
        sig = None if cur is None else (cur["title"], cur["text"], cur["options"])
        if sig == self._sig:
            return
        self._sig = sig
        text = prompts.format_prompt(cur) if cur else ""
        prompts.LAST["text"] = text
        self.edit.setPlaceholderText(text or self.DEFAULT_PLACEHOLDER)
        if cur:
            self.say(text)
            hint = prompts.keys_hint(cur)
            if hint:
                self.say("  " + hint)

    def say(self, text):
        self.log.appendPlainText(text)

    def run(self, text):
        self.say("> " + text if text else "> (repeat)")
        return self.ctrl.submit(text)

    def _enter(self):
        text = self.edit.text()
        self.edit.clear()
        self._hist_pos = None
        self.run(text)

    def focus(self):
        self.show()
        self.edit.setFocus()
        self.edit.selectAll()

    def eventFilter(self, obj, ev):
        if obj is self.edit and ev.type() == QtCore.QEvent.KeyPress:
            k, txt = ev.key(), self.edit.text()
            if k == QtCore.Qt.Key_Space and (not txt.strip() or self._is_alias(txt)):
                self._enter()
                return True
            if k == QtCore.Qt.Key_Escape:
                self.edit.clear()
                self.ctrl.pending = None
                pan.set_on(False)
                runner.cancel_active()
                self.say("*Cancel*")
                return True
            if k in (QtCore.Qt.Key_Up, QtCore.Qt.Key_Down):
                self._history(-1 if k == QtCore.Qt.Key_Up else 1)
                return True
        return super().eventFilter(obj, ev)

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
