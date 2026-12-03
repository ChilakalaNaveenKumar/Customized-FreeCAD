"""Voice input for the AI chat: a Speak button and Cmd+Shift+Space run voice/listen,
an on-device speech helper that streams JSON lines. Qt is imported lazily so this imports headless."""
import json
import os
import re

HELPER = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))),
                      "voice", "listen")
KINDS = ("status", "partial", "final", "error")
PRIVACY = "System Settings &gt; Privacy &amp; Security &gt; %s"
FIXES = {
    "mic_denied": "Open " + PRIVACY % "Microphone" + ", turn on <b>listen</b> (AI CAD Voice), then click Speak again.",
    "speech_denied": "Open " + PRIVACY % "Speech Recognition" + ", turn on <b>listen</b> (AI CAD Voice), then click Speak again.",
    "unavailable": "Turn on Dictation in System Settings &gt; Keyboard &gt; Dictation (it downloads the "
                   "on-device speech model), then try again.",
    "no_input": "Pick a microphone in System Settings &gt; Sound &gt; Input.",
}
FIXES["mic_restricted"] = FIXES["mic_not_determined"] = FIXES["mic_denied"]
FIXES["speech_restricted"] = FIXES["speech_not_determined"] = FIXES["speech_denied"]
_SEND = re.compile(r"[\s,.;:!?-]*\b(?:and\s+|then\s+)?send(?:\s+it)?[\s.!?]*$", re.I)


def parse_line(raw):
    """One helper stdout line -> dict with a known key, or None for noise."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    raw = raw.strip()
    if not raw.startswith("{"):
        return None
    try:
        msg = json.loads(raw)
    except ValueError:
        return None
    return msg if isinstance(msg, dict) and any(k in msg for k in KINDS) else None


class LineBuffer:
    """Joins stdout chunks into whole lines; a partial line waits for the next chunk."""
    def __init__(self):
        self.rest = b""

    def feed(self, chunk):
        lines = (self.rest + chunk).split(b"\n")
        self.rest = lines.pop()
        return [m for m in map(parse_line, lines) if m]


def split_send(text):
    """'make it taller, send it' -> ('make it taller', True); no trailing send -> (text, False)."""
    m = _SEND.search(text or "")
    if not m:
        return (text or "").strip(), False
    return text[:m.start()].strip(), True


_VIEW = [(r"^(zoom|zoom in|closer|bigger)$", "in"), (r"^(zoom out|further|smaller)$", "out"),
         (r"^(fit|fit all|show (me )?everything|show all|zoom (to )?fit)$", "fit"),
         (r"^(top|plan) view$", "top"), (r"^front view$", "front"), (r"^(iso|3d|isometric) view$", "iso"),
         (r"^(rotate|turn) left$", "left"), (r"^(rotate|turn) right$", "right"), (r"^(show )?(the )?dollhouse$", "doll"),
         (r"^walk inside$", "walk"), (r"^open in blender$", "blender")]


def view_command(text):
    """A spoken view command (zoom, views, dollhouse, focus on X): its action key, or None for a normal request."""
    t = re.sub(r"[.!?,]+$", "", (text or "").strip().lower())
    for pat, key in _VIEW:
        if re.match(pat, t):
            return (key, None)
    m = re.match(r"^(focus on|zoom (in )?(on|to|into)|show me) (.+)$", t)
    if m and len(m.group(4).split()) <= 4 and not m.group(4).startswith(("how", "why", "what", "the whole")):
        return ("focus", re.sub(r"^(the|a) ", "", m.group(4)))
    for pat, key in _VIEW:
        if re.match(pat, t):
            return (key, None)
    return None


def run_view_command(cmd):
    import FreeCADGui as Gui
    import FreeCAD
    key, arg = cmd
    v = Gui.ActiveDocument.ActiveView if Gui.ActiveDocument else None
    if key == "blender":
        from . import view3d
        view3d._safe_blender(); return "opening in Blender"
    if key == "walk":
        from . import view3d
        view3d.walk(); return "walking inside (W/S/A/D, Esc to leave)"
    if v is None:
        return None
    if key == "in":
        Gui.SendMsgToActiveView("ZoomIn")
    elif key == "out":
        Gui.SendMsgToActiveView("ZoomOut")
    elif key == "fit":
        Gui.SendMsgToActiveView("ViewFit")
    elif key in ("top", "front", "iso"):
        getattr(v, {"top": "viewTop", "front": "viewFront", "iso": "viewIsometric"}[key])(); Gui.SendMsgToActiveView("ViewFit")
    elif key in ("left", "right"):
        r = v.getCameraOrientation()
        v.setCameraOrientation(FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), 30 if key == "left" else -30).multiply(r))
    elif key == "doll":
        from . import view3d
        view3d.dollhouse(not view3d.is_dollhouse())
    elif key == "focus":
        d = FreeCAD.ActiveDocument
        hits = [o for o in d.Objects if o.Label.lower() == arg] or [o for o in d.Objects if arg in o.Label.lower()]
        if not hits:
            return None
        from .tools.viewctl import focus
        focus.__wrapped__(target=[hits[0].Label], view="top" if hits[0].TypeId == "App::DocumentObjectGroup" else "iso", zoom=1.0)
    return "done: " + key + ((" " + arg) if arg else "")


def error_html(msg):
    fix = FIXES.get(msg.get("code"), "")
    return "Voice input: %s%s" % (msg.get("error", "unknown error"), ("<br>" + fix) if fix else "")


def _find_layout(lay, widget):
    if lay is None:
        return None
    if lay.indexOf(widget) >= 0:
        return lay
    for i in range(lay.count()):
        found = _find_layout(lay.itemAt(i).layout(), widget)
        if found:
            return found
    return None


def _continues(new, old):
    """True when the recognizer's new text revises/extends the old segment rather than starting a fresh one."""
    a, b = new.lower().split(), old.lower().split()
    if not a or not b:
        return True
    k = min(len(a), len(b), 2)
    return a[:k] == b[:k]


class Voice:
    def __init__(self, chat):
        from PySide import QtCore, QtGui, QtWidgets
        self.QtCore, self.QtGui = QtCore, QtGui
        self.chat = chat
        self.proc = None
        self.buf = LineBuffer()
        self.draft = ""
        self.result = False  # this take produced a final text or an error
        self.args = []  # helper flags; tests pass ["--dry"]

        self.btn = QtWidgets.QPushButton("\U0001F3A4 Speak", clicked=self.toggle)
        self.btn.setToolTip("Speak your request (Cmd+Shift+Space). Pause or press Esc to stop; "
                            "end with \"send it\" to send.")
        self.btn.setStyleSheet("min-width: 24px; padding: 3px 6px;")
        self.btn.setFocusPolicy(QtCore.Qt.NoFocus)
        row = _find_layout(chat.layout(), chat.send_btn)
        if row is not None:
            row.insertWidget(row.indexOf(chat.send_btn), self.btn)
        else:
            chat.layout().addWidget(self.btn)

        Shortcut = getattr(QtGui, "QShortcut", None) or QtWidgets.QShortcut
        try:
            import FreeCADGui
            mw = FreeCADGui.getMainWindow()
        except Exception:
            mw = None
        self.toggle_sc = Shortcut(QtGui.QKeySequence("Ctrl+Shift+Space"), mw or chat.window() or chat)
        self.toggle_sc.setContext(QtCore.Qt.ApplicationShortcut)
        self.toggle_sc.activated.connect(self.toggle)
        self.esc_sc = Shortcut(QtGui.QKeySequence(QtCore.Qt.Key_Escape), chat)
        self.esc_sc.setContext(QtCore.Qt.WidgetWithChildrenShortcut)
        self.esc_sc.setEnabled(False)
        self.esc_sc.activated.connect(self.stop)

        # chat's own filter swallows Esc in the input box before shortcuts see it
        voice = self

        class EscFilter(QtCore.QObject):
            def eventFilter(self, obj, ev):
                if (ev.type() == QtCore.QEvent.KeyPress and ev.key() == QtCore.Qt.Key_Escape
                        and voice.listening()):
                    voice.stop()
                    return True
                return False
        self.esc_filter = EscFilter(chat)
        chat.input.installEventFilter(self.esc_filter)

    def listening(self):
        return self.proc is not None

    def toggle(self):
        self.stop() if self.listening() else self.start()

    def start(self):
        QtCore = self.QtCore
        if not os.access(HELPER, os.X_OK):
            self.chat.say("error", "Voice input: the speech helper isn't built yet. In Terminal run "
                                   "<code>sh %s</code>" % os.path.join(os.path.dirname(HELPER), "build.sh"))
            return
        self.draft = self.chat.input.toPlainText()
        self.committed, self.last_partial = "", ""
        self.discarding = False
        self.buf = LineBuffer()
        self.result = False
        p = QtCore.QProcess(self.chat)
        p.readyReadStandardOutput.connect(self._read)
        p.finished.connect(self._finished)
        p.errorOccurred.connect(self._failed)
        self.proc = p
        self._ui(True, "Starting microphone...")
        p.start(HELPER, self.args)

    def discard(self):
        """The message was sent: end the take and ignore any text the recogniser still delivers."""
        self.discarding = True
        self.stop()

    def stop(self):
        p = self.proc
        if p is None:
            return
        p.terminate()  # SIGTERM: the helper flushes its last words as the final text
        self.QtCore.QTimer.singleShot(4000, lambda: self.proc is p and p.kill())

    def _ui(self, on, status=None):
        self.btn.setText("■ Stop" if on else "\U0001F3A4 Speak")
        self.esc_sc.setEnabled(on)
        if status is not None:
            self.chat.status.setText(status)

    def _join(self, piece, final=False):
        """Words said before a pause stay: after a pause the recognizer starts a new segment whose text holds only
        the new words, so a partial that no longer continues the last one commits the last one first."""
        last = getattr(self, "last_partial", "")
        if last and not _continues(piece, last):
            self.committed = (getattr(self, "committed", "") + " " + last).strip()
        self.last_partial = "" if final else piece
        said = (getattr(self, "committed", "") + " " + piece).strip()
        if final:
            self.committed = ""
        draft = (self.draft or "").strip()
        return (draft + " " + said).strip() if draft and not said.startswith(draft) else said

    def _set_input(self, text):
        self.chat.input.setPlainText(text)
        self.chat.input.moveCursor(self.QtGui.QTextCursor.End)

    def _read(self):
        if self.proc is None:
            return
        for msg in self.buf.feed(bytes(self.proc.readAllStandardOutput())):
            self._handle(msg)

    def _handle(self, msg):
        if getattr(self, "discarding", False):
            return  # sent already: late words must not land in the empty box
        if "error" in msg:
            self.result = True
            self._set_input(self.draft)
            self.chat.say("error", error_html(msg))
            self._ui(True, "")
        elif "partial" in msg:
            self._set_input(self._join(msg["partial"]))
            self.chat.status.setText("Listening... pause or press Esc to stop")
        elif "final" in msg:
            self.result = True
            text, send = split_send(self._join(msg["final"], final=True))
            if not text:
                self._set_input(self.draft)
                self.chat.status.setText("Didn't catch anything." if not send else "")
                return
            cmd = view_command(text) if not self.draft.strip() else None
            if cmd is not None:
                try:
                    done = run_view_command(cmd)
                except Exception as e:
                    done = None
                if done:  # handled on the spot: no round trip to the AI
                    self._set_input(self.draft)
                    self.chat.status.setText("Voice: " + done)
                    return
            self._set_input(text)
            self.chat.input.setFocus()
            if send and self.chat.send_btn.isEnabled():
                self.chat.status.setText("")
                self.QtCore.QTimer.singleShot(0, self.chat.send)
            else:
                self.chat.status.setText("Press Enter to send, or edit first.")
        elif msg.get("status") == "listening":
            self.chat.status.setText("Listening... speak, then pause")

    def _finished(self, *_):
        p, self.proc = self.proc, None
        if p is not None:
            for msg in self.buf.feed(bytes(p.readAllStandardOutput()) + b"\n"):
                self._handle(msg)
            if not self.result and not getattr(self, "discarding", False):
                self._set_input(self.draft)
                err = bytes(p.readAllStandardError()).decode("utf-8", "replace").strip()
                if p.exitCode() != 0 and err:
                    self.chat.say("error", "Voice input stopped: %s" % err[-300:])
            p.deleteLater()
        self._ui(False, None if self.result else "")

    def _failed(self, err):
        if err == self.QtCore.QProcess.FailedToStart:
            self.chat.say("error", "Voice input: couldn't start %s" % HELPER)
            self.proc = None
            self._ui(False, "")


def attach(chat):
    """Add the Speak button and shortcuts to a chat panel; returns the Voice object (kept on chat.voice)."""
    chat.voice = Voice(chat)
    return chat.voice
