"""AI dock (right side): chat with Claude Code driving FreeCAD through `fc`, plus a step timeline with replay."""
import json
import os
import shutil

import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from . import brief, replay

PLAY_STOPPED = "Play stopped: the AI is working on the model."


def panel_guard():
    """(blocked, message): whether the panel's timeline may not move the model right now."""
    why = replay.panel_blocked()
    return (True, PLAY_STOPPED) if why else (False, None)


CLIENT = os.path.expanduser("~/workarea/ai-cad/aibridge/client")
WORKDIR = os.path.expanduser("~/workarea/ai-cad/chat")
PROMPT = (
    "You build in the user's open FreeCAD model, only through the `fcad` command in Bash (`cadkg` is for looking things up). Each message comes with the "
    "model state and the help of the tools that fit it; the full tool list is below. `fcad help <tool>` only for a "
    "tool whose help you don't have yet. Lengths take units (12'6\", 3.5m, 900mm). A failed call changes nothing: read its hint and correct the call; if the same call fails twice, "
    "read `fcad help <tool>` and change approach instead of repeating it.\n"
    "Only `fcad` and `cadkg` run in Bash: run a script file with `fcad python file=...` or `fcad batch < file`, never "
    "python3, bash, sed or which (they are blocked), and change files with Edit. Arguments holding JSON (`{...}`) are blocked inline by the shell checker: put the "
    "whole command line in a file and run `fcad batch < file`. When a tool fits (schematic, "
    "drawing_set, furniture...) call it rather than drawing the same thing yourself in Python. Look at pictures when "
    "a stage or sheet is finished, not after every step. Drawings live in the model and on TechDraw pages; write "
    "SVG/PDF files only when the user asks for a file.\n"
    "Design like an architect. A house gets a real program (entry, living, kitchen and dining, bedrooms, baths, "
    "storage) with sensible sizes and circulation, a massing and roof style chosen for it (hip, gable, shed, flat - not "
    "always a gable box), windows where rooms need light, and a finished, furnished interior: finishes, furniture and "
    "fixtures in every room are part of the job, not extras. Don't add other buildings or site works (pool, garage, "
    "court) unless asked.\n"
    "Objects, machines and electronics too, not only buildings. `fcad python <<'EOF' ... EOF` runs FreeCAD Python in "
    "the open model: the whole API and the installed add-ons (Fasteners: real threaded ISO screws/nuts; Gears; "
    "SheetMetal; Reinforcement: rebar; Cables: building electrics; dodo: pipes; FrameForge: profile frames; Lattice2; "
    "Curves; Woodworking; A2plus; KiCad StepUp and PCB). Before using an API you haven't used, `fcad how_to "
    "query=...` for a verified recipe. `component` builds drone/electronic parts from real sub-parts (every pin, "
    "screw, coil); `parts_sheet` lays every part out flat with sizes (the object's 'floor plan'); `explode` pulls an "
    "assembly apart; `look target=... isolate=1` inspects one part; `bill_of_materials` lists parts and fixings. "
    "Circuits: always draw the full circuit with `schematic` - every component (R, C, diode, IC with every used pin "
    "numbered and named), its value and every connection; never replace a section with a labelled box (a block diagram "
    "is only an extra overview). schematic, drawing_set, parts_sheet and block_diagram also put each sheet on a "
    "TechDraw page (crisp, printable); a sheet you draw yourself with `fcad python` goes on one with `fcad sheet_page "
    "refs=<group>`. Lay sections out with room to spare, then inspect each section zoomed (`fcad look "
    "view=top target=<labels> size=1600x1000`) and move anything whose text overlaps or is unreadable before you "
    "reply. When the user says focus on / zoom into / show me X, run `fcad focus target=X zoom=...` so their own screen "
    "shows it face-on and large, then explain it.\n"
    "For an object: 1 brief (what it is, how it works, the parts list), 2 parts sheet + wiring diagram, 3 the 3D "
    "parts and assembly, 4 exploded and close-up views + bill of materials. `fcad render view=...` makes a photoreal "
    "picture with Blender (exterior, inside a room, dollhouse, or the user's current view) - offer one when a design "
    "is done. If the user is learning, say in one line "
    "what each part does as you add it, and make the decisions yourself instead of asking.\n"
    "A new building goes in stages; stop for the user's approval after each (`fcad stage name=... waiting=1`):\n"
    "1 brief: the program (levels, rooms with sizes, total area, style) and what is unclear. No geometry.\n"
    "2 plan: the 2D floor plan per level with plan_room / plan_dimension / plan_text; `fcad verify views=top`, Read "
    "the PNG, show the rooms and areas. Ceilings and lighting: `fcad drawing_set sheets=ceiling "
    "ceilings=Living:beams,Entry:tray,... ceiling_height=3.2m` (reflected ceiling plan) - don't draw one yourself.\n"
    "3 design: choose a palette (`fcad palette`) and for each room its floor, wall colour or accent wall and ceiling "
    "style; then draw the furnished floor plan - one `furniture ... plan_only=1` call per piece, the table alone "
    "is not the design (bath: toilet, vanity, "
    "shower or tub; kitchen: counter with sink and cooktop, uppers, fridge; living: sofa, chairs, coffee table, tv "
    "unit, rug, lamp, plant; dining: table; bedroom: bed, nightstands, wardrobe). Keep walkways (900 mm) and door "
    "swings clear. `fcad verify views=top`, Read it, and give the user a short table.\n"
    "4 model: walls_from_plan (tell the user what it changed: clear room sizes), doors, windows, slabs, stairs, roof; "
    "`finish` every room; `furnish_from_plan room=...` one room at a time; hide the Floor plan; fix every CHECK warning. "
    "`fcad verify views=iso,front,top,dollhouse,inside:<main room>` and check every picture; `fcad bill_of_materials` "
    "for the parts list.\n"
    "5 review: changes the user asks for. Small changes to an existing model skip the stages.\n"
    "Every change becomes a numbered step (`fcad replay_list`); to change an earlier step use `fcad step_edit n=N "
    "args='{...}' dry_run=1`, then for real, and tell the user what changed downstream; `step_delete` removes a step. "
    "Before you say anything is done run `fcad verify`, Read the PNG and fix what is wrong first. When the house is "
    "done, `fcad present view=dollhouse` and tell the user the Walk inside button (top toolbar) lets them walk "
    "through it. Reply briefly.\n"
    "Your steps run in your own copy of the model; the user's window shows them a moment later. Carry on when you are "
    "sure. `fcad window_wait` before you ask the user to look; `fcad peek` checks things with Python without making a step; `fcad look` pictures your copy at once, `fcad "
    "window_shot` shows exactly what the user sees; `fcad window_play` replays steps in their window.\n"
    "A downloaded library holds real people, ready-made models (chairs, plants, lamps, decor), scanned materials and "
    "HDRI skies: `fcad asset_find`, then asset_place, material_apply or render_env.\n"
    "Ask before you think. On any request that builds or changes more than one thing, your FIRST action, before "
    "any planning or reasoning about the design, is one message with several `cadkg ask \"<question>\"` Bash calls "
    "side by side (about 5, each with a 300 s timeout): one exact question per thing you need to know (which tool or "
    "function does it, its arguments, how the parts connect, what breaks on that path). The answers come back with "
    "evidence (function, arguments, file:line); build from them and do not work the same thing out yourself. Ask "
    "another round when a new unknown appears. Questions for the user go to the user, not to cadkg. `cadkg search "
    "<words>` is the instant keyword lookup.")
# what the in-app AI may do: the whole FreeCAD API through fcad (incl. `fcad python`), files under ai-cad, web lookups
ALLOWED = ["Bash(fcad:*)", "Bash(fcad *)", "Bash(ls *)", "Bash(mkdir *)", "Bash(cat *)", "Bash(head *)", "Bash(tail *)",
           "Bash(wc *)", "Bash(cadkg ask *)", "Bash(cadkg search *)", "Bash(cadkg neighbors *)", "Read", "Glob", "Grep",
           "WebSearch", "WebFetch",
           "Write(~/workarea/ai-cad/**)", "Edit(~/workarea/ai-cad/**)"]
INBOX = os.path.join(WORKDIR, "inbox.jsonl")
OUTBOX = os.path.join(WORKDIR, "outbox.jsonl")
_dock = None


def _log(msg):
    FreeCAD.Console.PrintLog("AIBridge chat: %s\n" % msg)


_LOGIN_PATH = []


KG_DIR = os.path.expanduser("~/workarea/ai-cad/kg")
MODEL = "claude-opus-5-5"          # owner 2026-12-06: main chat on Opus
HELPER_MODEL = "claude-sonnet-5-5"  # cadkg ask and helpers: Sonnet tested best on ask


def _child_env():
    """Environment for claude and the fcad calls it makes. Opened from the Dock, FreeCAD hands down its own Python
    (PYTHONHOME) and a bare PATH, which breaks fcad and the user's own Claude hooks (node not found)."""
    env = QtCore.QProcessEnvironment.systemEnvironment()
    for k in ("PYTHONHOME", "PYTHONPATH", "PYTHONEXECUTABLE", "PYTHONNOUSERSITE", "DYLD_LIBRARY_PATH",
              "DYLD_FALLBACK_LIBRARY_PATH", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "QTWEBENGINEPROCESS_PATH"):
        env.remove(k)
    if not _LOGIN_PATH:
        import subprocess
        try:
            out = subprocess.run(["/bin/zsh", "-lc", 'printf %s "$PATH"'], capture_output=True, text=True, timeout=5,
                                 env={"HOME": os.path.expanduser("~"), "USER": os.environ.get("USER", "")}).stdout.strip()
        except Exception:
            out = ""
        _LOGIN_PATH.append(out or "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin")
    env.insert("PATH", os.pathsep.join((CLIENT, KG_DIR, _LOGIN_PATH[0], env.value("PATH", "/usr/bin:/bin"))))
    # helper work (cadkg ask, later sub-agents) runs on HELPER_MODEL unless the HelperModel preference says otherwise
    env.insert("CADKG_MODEL", FreeCAD.ParamGet(PARAM).GetString("HelperModel", "") or HELPER_MODEL)
    return env


def _warm():
    """First message used to pause the window ~1 s: login PATH lookup + building the search indexes. Done early."""
    def go():
        try:
            _child_env()
            from . import brief
            brief._kbmod().index()
            brief.kbsql().vocab()
        except Exception as e:
            _log("warm-up: %s" % e)
    import threading
    threading.Thread(target=go, daemon=True).start()


def _claude():
    for p in (shutil.which("claude"), os.path.expanduser("~/.local/bin/claude"), "/opt/homebrew/bin/claude"):
        if p and os.path.exists(p):
            return p
    return None


_KEY_EVENTS = frozenset((QtCore.QEvent.ShortcutOverride, QtCore.QEvent.KeyPress))


class Chat(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.session = None
        self.ctx_tokens = 0    # context size of the latest model call in this session
        self.history = {}      # document name -> [(user text, AI final reply)] for the rollover recap
        self.reply, self.turn_ctx = "", False
        self.proc = None
        self.buf = b""
        self.play_timer = QtCore.QTimer(self, interval=1200, timeout=self._play_tick)
        self.steps_mtime = None
        self.mode = "cli"
        self.out_pos = os.path.getsize(OUTBOX) if os.path.exists(OUTBOX) else 0
        self.waiting = False
        self.seen_steps = {}   # replay folder -> step keys already echoed into the chat
        self.play_doc = None
        self.sent_at = 0
        self.logs = {}         # document name -> chat html, so each model keeps its own conversation
        self.log_doc = None
        self.out_rest = ""
        self.busy = False  # a goto/re-apply is running; thumbnails pump events, so timers and clicks can re-enter
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)

        # where a building job stands: Brief > Floor plan > 3D model > Review (set by the AI's `stage` tool)
        self.stage_bar = QtWidgets.QLabel("")
        self.stage_bar.setTextFormat(QtCore.Qt.RichText)
        self.stage_bar.setWordWrap(True)
        self.stage_bar.hide()
        lay.addWidget(self.stage_bar)
        self.log = QtWidgets.QTextBrowser()
        self.log.setOpenExternalLinks(False)
        self.log.installEventFilter(self)
        lay.addWidget(self.log, 1)
        arow = QtWidgets.QHBoxLayout()
        self.b_approve = QtWidgets.QPushButton("Approve, next stage", clicked=lambda: self._quick(
            "Approved. Go ahead with the next stage."))
        self.b_revise = QtWidgets.QPushButton("Change something...", clicked=lambda: (
            self.input.setPlainText("Before the next stage, change: "), self.input.setFocus(),
            self.input.moveCursor(QtGui.QTextCursor.End)))
        for b in (self.b_approve, self.b_revise):
            b.hide()
            arow.addWidget(b)
        self.gate_left = 0   # stage gate: no answer in 30 s = approved (user decision 2026-12-04)
        self.gate_timer = QtCore.QTimer(self)
        self.gate_timer.setInterval(1000)
        self.gate_timer.timeout.connect(self._gate_tick)
        self.b_revise.clicked.connect(self._gate_stop)
        lay.addLayout(arow)
        self.stage_sig = None

        self.input = QtWidgets.QPlainTextEdit()
        self.input.setPlaceholderText("Ask the AI to build or change something. Enter sends, Shift+Enter new line.")
        self.input.setFixedHeight(70)
        self.input.installEventFilter(self)
        lay.addWidget(self.input)
        row = QtWidgets.QHBoxLayout()
        self.status = QtWidgets.QLabel("")
        self.send_btn = QtWidgets.QPushButton("Send", clicked=self.send)
        self.stop_btn = QtWidgets.QPushButton("Stop", clicked=self.stop)
        self.new_btn = QtWidgets.QPushButton("New chat", clicked=self.new_chat)
        self.stop_btn.setEnabled(False)
        row.addWidget(self.status, 1)
        for b in (self.new_btn, self.stop_btn, self.send_btn):
            row.addWidget(b)
        lay.addLayout(row)

        box = QtWidgets.QGroupBox("Steps")
        bl = QtWidgets.QVBoxLayout(box)
        bl.setSpacing(4)
        prm = FreeCAD.ParamGet(PARAM)
        # one control for watching the AI: off, or the speed the steps are shown at
        self.show_speed = QtWidgets.QComboBox()
        self.show_speed.addItems(["Watch: slow", "Watch: medium", "Watch: fast", "Watch: off"])
        self.show_speed.setToolTip("See every change the AI makes: its button, the cursor drawing, the walls rising")
        cur_w = "off" if not prm.GetBool("ShowSteps", True) else {"normal": "medium"}.get(prm.GetString("ShowSpeed", "fast"), prm.GetString("ShowSpeed", "fast"))
        self.show_speed.setCurrentText("Watch: " + cur_w)

        def _watch(t):
            w = t.split(": ", 1)[-1]
            FreeCAD.ParamGet(PARAM).SetBool("ShowSteps", w != "off")
            if w != "off":
                FreeCAD.ParamGet(PARAM).SetString("ShowSpeed", w)
        self.show_speed.currentTextChanged.connect(_watch)
        self.show_details = QtWidgets.QCheckBox("Details")
        self.show_details.setToolTip("Also list every command the AI runs in the chat")
        self.show_details.setChecked(prm.GetBool("ShowDetails", False))
        self.show_details.toggled.connect(lambda on: FreeCAD.ParamGet(PARAM).SetBool("ShowDetails", on))
        self.step_label = QtWidgets.QLabel("no steps yet")
        self.step_label.setWordWrap(True)
        self.slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.slider.setPageStep(1)
        self.slider.sliderReleased.connect(lambda: self.goto(self.slider.value()))
        self.slide_timer = QtCore.QTimer(self, singleShot=True, interval=250,
                                         timeout=lambda: self.goto(self.slider.value()))
        self.slider.valueChanged.connect(lambda _v: None if self.slider.isSliderDown() else self.slide_timer.start())
        ctl = QtWidgets.QHBoxLayout()
        self.b_first = QtWidgets.QPushButton("|<", clicked=lambda: self.goto(0))
        self.b_prev = QtWidgets.QPushButton("<", clicked=lambda: self.goto(self.slider.value() - 1))
        self.b_play = QtWidgets.QPushButton("Play", clicked=self.toggle_play)
        self.b_next = QtWidgets.QPushButton(">", clicked=lambda: self.goto(self.slider.value() + 1))
        self.b_last = QtWidgets.QPushButton(">|", clicked=lambda: self.goto(self.slider.maximum()))
        self.b_change = QtWidgets.QPushButton("Edit", clicked=self.change_step)
        self.b_change.setToolTip("Ask the AI to change the step shown above; later steps are re-run on top")
        for b in (self.b_first, self.b_prev, self.b_play, self.b_next, self.b_last, self.b_change):
            ctl.addWidget(b)
        self.b_apply = QtWidgets.QPushButton("At the latest step", clicked=self.apply_later)
        self.b_apply.hide()  # only while viewing an earlier step
        for w in (self.slider, self.b_first, self.b_prev, self.b_play, self.b_next, self.b_last, self.b_apply, self.b_change,
                  self.send_btn, self.stop_btn, self.new_btn):
            w.installEventFilter(self)
        self.b_apply.setEnabled(False)
        # long texts must not set the dock's minimum width, or the user can't drag it narrower
        for w in (self.step_label, self.b_apply, self.status):
            w.setSizePolicy(QtWidgets.QSizePolicy.Ignored, w.sizePolicy().verticalPolicy())
        bl.addWidget(self.step_label)
        bl.addWidget(self.slider)
        bl.addLayout(ctl)
        bl.addWidget(self.b_apply)
        opt = QtWidgets.QHBoxLayout()
        opt.addWidget(self.show_speed, 1)
        opt.addWidget(self.show_details)
        bl.addLayout(opt)
        lay.addWidget(box)

        # FreeCAD.qss gives every QPushButton min-width 80px + 12px padding: eight of them locked the dock at 586 px
        for b in self.findChildren(QtWidgets.QPushButton):
            b.setStyleSheet("min-width: 24px; padding: 3px 6px;")
        for b in (self.b_first, self.b_prev, self.b_play, self.b_next, self.b_last, self.b_apply, self.b_change):
            b.setSizePolicy(QtWidgets.QSizePolicy.Ignored, b.sizePolicy().verticalPolicy())
            b.setMinimumWidth(30)
        # nothing polls at idle: the timeline/stage refresh on replay change notices (every bridge call, undo/redo,
        # save, document switch); the dev-session outbox is read only while a request waits for its reply
        self.outbox_timer = QtCore.QTimer(self, interval=1000, timeout=self._poll_outbox)
        replay.LISTENERS.append(self._replay_changed)
        QtCore.QTimer.singleShot(0, self.refresh_steps)
        self.say("AI", "Hi. Tell me what to build, e.g. <i>a 30 x 44 ft ranch house, 3 bedrooms</i>. "
                       "Every change I make becomes a step below: scrub back, change something, and the later "
                       "steps can be re-applied on top.")
        from . import voice
        voice.attach(self)  # Speak button + Cmd+Shift+Space

    # ---------------------------------------------------------------- chat
    def _replay_changed(self):
        try:
            self.refresh_steps()
        except RuntimeError:  # panel deleted
            if self._replay_changed in replay.LISTENERS:
                replay.LISTENERS.remove(self._replay_changed)

    def _set_waiting(self, on):
        # the dev connector's outbox is read while a reply is awaited (and in session mode, where it may speak later)
        self.waiting = on
        if (on or self.mode == "session") and not self.outbox_timer.isActive():
            self.outbox_timer.start()
        elif not on and self.mode != "session":
            self.outbox_timer.stop()

    def say(self, who, html, detail=False):
        if detail and not FreeCAD.ParamGet(PARAM).GetBool("ShowDetails", False):
            return  # each command is already shown in the model and the command line; the chat stays readable
        color = {"You": "#1f6feb", "AI": "#2da44e", "tool": "#8b949e", "error": "#cf222e"}.get(who, "#444")
        if who == "tool":
            self.log.append('<div style="color:%s;font-size:11px;margin-left:8px">%s</div>' % (color, html))
        else:
            self.log.append('<p><b style="color:%s">%s</b><br>%s</p>' % (color, who, html))
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def eventFilter(self, obj, ev):
        if ev.type() not in _KEY_EVENTS or not hasattr(self, "input"):
            return False  # paints, hovers...; or still building the panel
        if obj is not self.input and ev.type() in (QtCore.QEvent.ShortcutOverride, QtCore.QEvent.KeyPress):
            # typing anywhere in the panel goes to the input box, never to FreeCAD shortcuts (L,E = Leader...)
            mods = ev.modifiers() & (QtCore.Qt.ControlModifier | QtCore.Qt.MetaModifier | QtCore.Qt.AltModifier)
            if ev.text() and ev.text().isprintable() and not mods:
                ev.accept()
                if ev.type() == QtCore.QEvent.KeyPress:
                    self.input.setFocus()
                    self.input.insertPlainText(ev.text())
                return True
        if obj is self.input and ev.type() == QtCore.QEvent.ShortcutOverride:
            mods = ev.modifiers() & (QtCore.Qt.ControlModifier | QtCore.Qt.MetaModifier | QtCore.Qt.AltModifier)
            if ev.text() and not mods:
                ev.accept()  # plain keys belong to the text box, not FreeCAD's single-key shortcuts
                return True
        if obj is self.input and ev.type() == QtCore.QEvent.KeyPress:
            if ev.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter) and not ev.modifiers() & QtCore.Qt.ShiftModifier:
                self.send()
                return True
        return super().eventFilter(obj, ev)

    def new_chat(self):
        self.stop()
        self.session = None
        self.ctx_tokens = 0
        self.mode = "cli"
        if not self.waiting:
            self.outbox_timer.stop()
        self.log.clear()
        self.say("AI", "New chat. The model stays as it is.")

    def send(self):
        text = self.input.toPlainText().strip()
        if not text or self.proc is not None:
            return
        exe = _claude()
        self._stop_play()
        if getattr(self, "voice", None) is not None and self.voice.listening():
            self.voice.discard()   # otherwise the recogniser's last words are pasted back after sending
        self.input.clear()
        d0 = self._doc()
        self._was_empty = d0 is None or not any(getattr(o, "Shape", None) is not None and not o.Shape.isNull()
                                               for o in d0.Objects[:200])
        self.say("You", _html(text))
        os.makedirs(WORKDIR, exist_ok=True)
        self.last_text = text
        if self.mode == "session" or not exe:
            self._to_session(text)
            return
        from . import brief, server

        def call(tool, a):
            return server.handle_line(json.dumps({"id": 0, "tool": tool, "args": a}))["result"]
        hist = self.history.setdefault(self.log_doc, [])
        session, send_text = self.session, text
        if session and brief.should_roll(self.ctx_tokens, FreeCAD.ParamGet(PARAM).GetInt("RolloverTokens", brief.ROLLOVER_TOKENS)):
            send_text = brief.recap(hist) + text
            session, self.session, self.ctx_tokens = None, None, 0
            self.say("tool", "Started a fresh AI session to keep replies fast; the model and recent requests carry over.")
        hist.append((text, ""))
        self.reply, self.turn_ctx = "", False
        self._turn_mark = self._stage_mark()
        args = brief.claude_args(send_text, session, call, PROMPT, ALLOWED,
                                 FreeCAD.ParamGet(PARAM).GetString("Model", "") or MODEL)
        self.proc = QtCore.QProcess(self)
        env = _child_env()
        env.insert("AIBRIDGE_PORT", os.environ.get("AIBRIDGE_PORT", "47800"))  # this window's bridge, not another's
        self.piped = False
        d = self._doc()
        if d is not None and FreeCAD.ParamGet(PARAM).GetBool("Pipeline", True):
            # the AI works in its own hidden FreeCAD; this window only receives the finished steps (no freezes)
            from . import pipeline
            port = pipeline.PIPE.begin(d)
            if port:
                env.insert("AIBRIDGE_PORT", str(port))
                env.insert("AIBRIDGE_PIPE", "1")
                self.piped = True
        self.proc.setProcessEnvironment(env)
        self.proc.setWorkingDirectory(WORKDIR)
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.readyReadStandardError.connect(self._stderr)
        self.proc.errorOccurred.connect(self._proc_error)
        self.not_logged_in = False
        self.proc.finished.connect(self._done)
        self.buf = b""
        self._busy(True)
        self.proc.start(exe, args)
        self.proc.closeWriteChannel()  # claude otherwise waits 3 s for stdin and prints a warning

    def stop(self):
        if self.proc is not None:
            self.proc.terminate()  # lets claude stop its own fcad children; kill if it hangs
            p = self.proc
            QtCore.QTimer.singleShot(2000, lambda: p.kill() if p.state() != QtCore.QProcess.NotRunning else None)
        elif self.waiting:
            import time
            with open(INBOX, "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": time.time(), "cancel": True,
                                    "doc": self._doc().Name if self._doc() else None}) + "\n")
            self._set_waiting(False)
            self.status.setText("")
            self.stop_btn.setEnabled(False)
            self.say("tool", "request withdrawn")

    def _stderr(self):
        if self.proc is None:
            return
        err = bytes(self.proc.readAllStandardError()).decode("utf-8", "replace").strip()
        _log(err)
        if not err or "Not logged in" in err:
            return
        if err.lower().startswith(("warning", "note", "info")):
            self.say("tool", _esc(err[-300:]))  # notices are not failures
        else:
            self.say("error", _esc(err[-400:]))

    def _proc_error(self, err):
        if err == QtCore.QProcess.FailedToStart:
            self.say("error", "could not start the claude command: %s" % _esc(self.proc.errorString() if self.proc else ""))
            self.proc = None
            self._busy(False)
            if getattr(self, "piped", False):   # begin() ran: without this the pause meter and banner never stop
                self.piped = False
                from . import pipeline
                pipeline.PIPE.end_turn()

    def _busy(self, on):
        import time
        if on:
            self.b_approve.hide()
            self.b_revise.hide()
            self._t0, self._phase, self._chars = time.time(), "thinking", 0
            if getattr(self, "_clock", None) is None:
                self._clock = QtCore.QTimer(self)
                self._clock.setInterval(1000)
                self._clock.timeout.connect(self._tick)
            self._clock.start()  # only while the AI works; idle stays at zero work
        elif getattr(self, "_clock", None) is not None:
            self._clock.stop()
        self.stage_sig = None  # re-read the stage when the AI is done
        self.send_btn.setEnabled(not on)
        self.stop_btn.setEnabled(on)
        self.status.setText("thinking... 0:00" if on else "")
        for b in (self.b_first, self.b_prev, self.b_play, self.b_next, self.b_last, self.slider, self.b_apply, self.b_change):
            b.setEnabled(not on)

    def _tick(self):
        import time
        if self.proc is None:
            return
        sec = int(time.time() - getattr(self, "_t0", time.time()))
        ph = self._phase
        if ph.startswith("writing") and self._chars:
            ph += " (%.1f kB)" % (self._chars / 1000.0)
        self.status.setText("%s... %d:%02d" % (ph, sec // 60, sec % 60))

    def _stream(self, e):
        """Partial chunks: say what the AI is doing between finished steps (a long batch is written for minutes)."""
        t = e.get("type")
        if t == "content_block_start":
            b = e.get("content_block") or {}
            k = b.get("type")
            self._chars = 0
            if k == "thinking":
                self._phase = "thinking"
            elif k == "text":
                self._phase = "writing the reply"
            elif k == "tool_use":
                n = b.get("name") or ""
                self._phase = {"Write": "writing a script", "Edit": "editing a script", "Bash": "writing the next step",
                               "Read": "reading"}.get(n, "preparing " + n)
        elif t == "content_block_delta":
            dl = e.get("delta") or {}
            self._chars += len(dl.get("partial_json") or dl.get("text") or dl.get("thinking") or "")
        elif t == "message_start":
            self._phase, self._chars = "thinking", 0
        self._tick()

    def _read(self):
        self.buf += bytes(self.proc.readAllStandardOutput())
        *lines, self.buf = self.buf.split(b"\n")
        for ln in lines:
            try:
                ev = json.loads(ln)
            except ValueError:
                continue
            self._event(ev)

    def _event(self, ev):
        t = ev.get("type")
        if t == "stream_event":
            self._stream(ev.get("event") or {})
            return
        if ev.get("session_id"):
            self.session = ev["session_id"]
        if t in ("assistant", "result"):
            n = brief.usage_tokens((ev.get("message", {}) if t == "assistant" else ev).get("usage"))
            if n and (t == "assistant" or not self.turn_ctx):  # a result's usage sums the whole turn
                self.ctx_tokens = n
                self.turn_ctx = self.turn_ctx or t == "assistant"
        if t == "assistant":
            for c in ev.get("message", {}).get("content", []):
                if c.get("type") == "text" and c.get("text", "").strip() and "Not logged in" in c["text"]:
                    self.not_logged_in = True
                elif c.get("type") == "text" and c.get("text", "").strip():
                    self.reply = c["text"]
                    self.say("AI", _md(c["text"]))
                elif c.get("type") == "tool_use":
                    inp = c.get("input", {})
                    cmd = inp.get("command") or inp.get("file_path") or json.dumps(inp)[:120]
                    line = _tool_line(c.get("name"), inp, cmd)
                    self._phase, self._chars = ("running: " + line)[:60], 0
                    self._tick()
                    self.say("tool", "&#9656; " + _esc(line), detail=True)
        elif t == "user":
            for c in ev.get("message", {}).get("content", []):
                if isinstance(c, dict) and c.get("type") == "tool_result":
                    line, failed = _result_line(c.get("content"), with_status=True)
                    if failed:
                        self.say("tool", "&nbsp;&nbsp;&#8634; attempt failed, the AI corrects it: " + _esc(line)[:240],
                                 detail=True)
                    elif line:
                        self.say("tool", "&nbsp;&nbsp;" + _esc(line)[:300], detail=True)
            self.refresh_steps()
        elif t == "result" and "Not logged in" in str(ev.get("result")):
            self.not_logged_in = True
        elif t == "result" and ev.get("is_error"):
            self.say("error", _esc(str(ev.get("result") or ev.get("subtype"))))

    def _done(self, code, _status=None):
        h = self.history.get(self.log_doc)
        if h and self.reply:
            h[-1] = (h[-1][0], self.reply)
        self._fit()
        self.proc = None
        self._busy(False)
        if code not in (0, None) and self.not_logged_in:
            self.mode = "session"
            self.say("error", "The claude command on this computer is not logged in (run <b>claude</b> in a Terminal "
                              "and type /login once). Until then this chat goes to the Claude Code session "
                              "that is developing this app.")
            self._to_session(self.last_text)
        elif code not in (0, None):
            self.say("error", "stopped (exit %s)" % code)
        if getattr(self, "piped", False):
            from . import pipeline
            pipeline.PIPE.end_turn()
        self._stage_follow()
        self.refresh_steps()

    def _stage_mark(self):
        """(stage.json time, steps) before a turn, to see afterwards whether the AI moved the stage itself."""
        d = self._doc()
        if d is None:
            return None
        p = os.path.join(replay.replay_dir(d), "stage.json")
        return (os.path.getmtime(p) if os.path.exists(p) else 0, len(replay.steps(d)))

    def _stage_follow(self):
        # A change to a model that already has walls skips the stages, and the AI then doesn't say so: the bar
        # would still read "Design - waiting for you" over a finished house. Move it to Review instead.
        mark, self._turn_mark = getattr(self, "_turn_mark", None), None
        d = self._doc()
        if not mark or d is None:
            return
        p = os.path.join(replay.replay_dir(d), "stage.json")
        try:
            if not os.path.exists(p) or os.path.getmtime(p) != mark[0] or len(replay.steps(d)) <= mark[1]:
                return
            with open(p, encoding="utf-8") as f:
                st = json.load(f)
            if st.get("stage") not in ("brief", "plan", "design"):
                return
            if any(type(getattr(o, "Proxy", None)).__name__ == "_Wall" for o in d.Objects):
                new = {"stage": "review", "note": "changes on the built model", "waiting": False}
            elif st.get("stage") in ("brief", "plan") and {s.get("tool") for s in replay.steps(d)[mark[1]:]} & {
                    "furniture", "palette", "finish", "furnish_from_plan", "modular_kitchen", "interior_item"}:
                new = {"stage": "design", "note": "finishes and furniture plan", "waiting": True}
            else:
                return
            with open(p, "w", encoding="utf-8") as f:
                json.dump(new, f)
            self.stage_sig = None
        except Exception:
            pass

    # ---------------------------------------------------------------- dev connector: Claude Code session via files
    def _to_session(self, text):
        import time
        with open(INBOX, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.time(), "text": text, "doc": self._doc().Name if self._doc() else None}) + "\n")
        self._set_waiting(True)
        self.sent_at = time.time()
        self.status.setText("sent to Claude Code session, waiting...")
        self.stop_btn.setEnabled(True)
        self.send_btn.setEnabled(True)

    def _fit(self):
        # only when the turn built the first geometry: on a big model ViewFit paused the window ~2.7 s and moved
        # the person's camera after every message
        if not getattr(self, "_was_empty", False):
            return
        try:
            Gui.SendMsgToActiveView("ViewFit")
        except Exception:
            pass

    def _poll_outbox(self):
        import time
        if self.waiting and self.sent_at and time.time() - self.sent_at > 90:
            self.sent_at = 0  # say it once
            self.say("error", "No reply from a Claude Code session after 90 s. If none is watching this chat, press "
                              "Stop and log the claude command in (run <b>claude</b> in a Terminal, type /login).")
        if not os.path.exists(OUTBOX):
            return
        size = os.path.getsize(OUTBOX)
        if size < self.out_pos:
            self.out_pos, self.out_rest = 0, ""  # file was truncated or replaced
        if size == self.out_pos:
            return
        with open(OUTBOX, "rb") as f:
            f.seek(self.out_pos)
            data = self.out_rest + f.read().decode("utf-8", "replace")
        self.out_pos = size
        lines = data.split("\n")
        self.out_rest = lines.pop()  # a half-written last line waits for the next poll
        for ln in lines:
            try:
                m = json.loads(ln)
            except ValueError:
                continue
            self.say(m.get("who", "AI"), _md(m.get("text", "")))
            if m.get("done"):
                self._fit()
                self._set_waiting(False)
                self.status.setText("")
                self.stop_btn.setEnabled(False)

    # ---------------------------------------------------------------- steps / replay
    def _doc(self):
        return FreeCAD.ActiveDocument

    def _waiting(self, d):
        """Pending steps that re-apply will run, in order: they sit on the timeline after the last done step."""
        from . import registry
        registry.ensure()
        return [s for s in replay.pending(d) if s["result"].get("ok") and registry.TOOLS.get(s["tool"], {}).get("mutates")]

    def _swap_log(self, d):
        name = d.Name if d else None
        if name == self.log_doc:
            return
        if self.log_doc is not None:
            self.logs[self.log_doc] = self.log.toHtml()
        self.log_doc = name
        if name in self.logs:
            self.log.setHtml(self.logs[name])
            self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())
        elif self.logs or self.log.toPlainText().strip():
            self.log.clear()
            self.say("AI", "This is the chat for %s." % _esc(d.Label if d else ""))

    STAGE_NAMES = (("brief", "Brief"), ("plan", "Floor plan"), ("design", "Design"), ("model", "3D model"),
                   ("review", "Review"))

    def _refresh_stage(self, d):
        st = None
        try:
            with open(os.path.join(replay.replay_dir(d), "stage.json"), encoding="utf-8") as f:
                st = json.load(f)
        except (OSError, ValueError, AttributeError):
            pass
        sig = json.dumps(st, sort_keys=True)
        if sig == self.stage_sig:
            return
        self.stage_sig = sig
        if not st:
            self.stage_bar.hide()
            self.b_approve.hide()
            self.b_revise.hide()
            return
        keys = [k for k, _ in self.STAGE_NAMES]
        cur = keys.index(st["stage"]) if st.get("stage") in keys else 0
        parts = []
        for i, (k, label) in enumerate(self.STAGE_NAMES):
            if i < cur:
                parts.append('<span style="color:#2da44e">&#10003; %s</span>' % label)
            elif i == cur:
                parts.append('<b style="color:#1f6feb">%s%s</b>' % (label, " &ndash; waiting for you" if st.get("waiting") else ""))
            else:
                parts.append('<span style="color:#8b949e">%s</span>' % label)
        self.stage_bar.setText(" &rsaquo; ".join(parts))
        self.stage_bar.show()
        last = getattr(self, "_last_stage", None)
        self._last_stage = st.get("stage")
        if st.get("stage") in ("model", "review") and last in ("brief", "plan", "design"):
            try:  # the 3D build is done: show it in 3D, not the top view the plan was drawn in
                Gui.ActiveDocument.ActiveView.viewIsometric()
                Gui.SendMsgToActiveView("ViewFit")
            except Exception:
                pass
        review = st.get("stage") == "review"
        self.b_approve.setText("Looks good" if review else "Approve, next stage")
        self.b_approve.clicked.disconnect()
        self.b_approve.clicked.connect(lambda: self._quick(
            "Looks good, thanks." if review else "Approved. Go ahead with the next stage."))
        wait = bool(st.get("waiting")) and self.proc is None and not self.waiting
        self.b_approve.setVisible(wait)
        self.b_revise.setVisible(wait)
        self._gate_label = self.b_approve.text()
        if wait and not review and not self.gate_timer.isActive() and getattr(self, "_gate_for", None) != sig_of(st):
            self._gate_for = sig_of(st)
            self.gate_left = GATE_SECONDS
            self.gate_timer.start()
            self._gate_tick(first=True)
        elif not wait:
            self._gate_stop()

    def _gate_tick(self, first=False):
        if not first:
            self.gate_left -= 1
        if self.proc is not None or self.b_approve.isHidden() or self.input.toPlainText().strip():
            self._gate_stop()   # the person is typing or something else started: never approve for them
            return
        if self.gate_left <= 0:
            self._gate_stop()
            self._quick("No answer within %d s, so this stage is approved. Go ahead with the next stage." % GATE_SECONDS)
            return
        self.b_approve.setText("%s (%d s)" % (self._gate_label, self.gate_left))

    def _gate_stop(self, *_a):
        if self.gate_timer.isActive():
            self.gate_timer.stop()
        lab = getattr(self, "_gate_label", None)
        if lab:
            self.b_approve.setText(lab)

    def _quick(self, text):
        self.input.setPlainText(text)
        self.send()

    def refresh_steps(self, force=False):
        d = self._doc()
        if d is not None and not self.busy:
            self._refresh_stage(d)
        if not self.busy:
            self._swap_log(d)
            if self.play_timer.isActive() and d is not self.play_doc:
                self._stop_play()  # the document changed under Play
        if d is None or (self.busy and not force):
            return
        p = os.path.join(replay.replay_dir(d), "steps.jsonl")
        sig = (p, os.path.getmtime(p) if os.path.exists(p) else 0,
               len(replay.pending(d)), replay.rewound_at(d))
        if sig == self.steps_mtime and not force:
            return
        self.steps_mtime = sig
        st = replay.steps(d)
        keys = {(x["n"], x["t"], x["tool"]) for x in st}
        seen = self.seen_steps.get(p)
        if self.mode == "session" and seen is not None and self.waiting:
            for x in st:
                if (x["n"], x["t"], x["tool"]) not in seen:
                    r = x["result"]
                    self.say("tool", "&#9656; %s: %s" % (x["tool"], _esc(str(r.get("summary") or r.get("error")))[:200]),
                             detail=True)
        self.seen_steps[p] = (seen or set()) | keys
        last = st[-1]["n"] if st else 0
        waiting = self._waiting(d)
        total = last + len(waiting)
        at = replay.rewound_at(d)
        cur = last if at is None else at
        self.slider.blockSignals(True)
        self.slider.setMaximum(total)
        self.slider.setValue(cur)
        self.slider.blockSignals(False)
        self._label(st, waiting, cur)
        # the row keeps its space so the buttons above never jump under the mouse
        if cur < total:
            self.b_apply.setText("Re-apply steps %d-%d" % (cur + 1, total))
            self.b_apply.setToolTip("You are viewing step %d of %d. Change anything here, then re-apply the later "
                                    "steps on top of it. Play or > re-applies them one at a time." % (cur, total))
            self.b_apply.setEnabled(True)
            self.b_apply.show()
        else:
            self.b_apply.setText("At the latest step")
            self.b_apply.setToolTip("")
            self.b_apply.setEnabled(False)
            self.b_apply.hide()

    def _label(self, st, waiting, n):
        last = st[-1]["n"] if st else 0
        total = last + len(waiting)
        s = next((x for x in st if x["n"] == n), None)
        tag = ""
        if s is None and n > last and n - last <= len(waiting):
            s, tag = waiting[n - last - 1], " (waiting)"
        if not total:
            self.step_label.setText("no steps yet")
        elif s is None:
            self.step_label.setText("Step 0 of %d: empty model" % total)
        else:
            what = s["result"].get("summary") or s["result"].get("error") or ""
            self.step_label.setText("Step %d of %d%s: %s - %s" % (n, total, tag, s["tool"], what[:120]))

    def _blocked(self):
        """True (and Play stopped, one quiet line) when the AI is using the bridge."""
        blocked, msg = panel_guard()
        if blocked:
            if self.play_timer.isActive():
                self.say("tool", msg)
            self._stop_play()
        return blocked

    def goto(self, n):
        d = self._doc()
        if d is None or self.proc is not None or self.busy:
            return
        if self._blocked():
            return
        self.busy = True
        try:
            self._goto(d, n)
        finally:
            self.busy = False

    def _goto(self, d, n):
        n = max(0, min(n, self.slider.maximum()))
        st = replay.steps(d)
        last = st[-1]["n"] if st else 0
        if n > last:
            self._forward_into_waiting(d, n, last)
            return
        r = replay.goto(d, n)
        if not r.get("ok") and r.get("code") == "history_gone" and self._confirm_rebuild(d, n):
            # undo can't reach that step (file reopened, or older than the undo limit): rebuild it
            from .tools import core
            self.status.setText("rebuilding steps 1-%d from the record..." % n)
            self.say("tool", "undo can't reach that far back; rebuilding steps 1-%d from the record" % n)
            QtWidgets.QApplication.processEvents()
            r = core.replay_goto(n=n, rebuild=1)
            self.status.setText("")
            if r.get("ok"):
                self.say("tool", _esc(r["summary"]) + ("<br>" + _esc(r["warning"]) if r.get("warning") else ""))
        if not r.get("ok"):
            self._stop_play()
            self.say("error", _esc(r.get("error", "")) + ("<br>" + _esc(r["hint"]) if r.get("hint") else ""))
        self.refresh_steps(force=True)

    def _forward_into_waiting(self, d, n, last):
        """Moving past the last done step re-applies waiting steps up to n."""
        from .tools import core
        if self._blocked():
            self.refresh_steps(force=True)
            return
        if replay.rewound_at(d) is not None:
            replay.goto(d, last)  # redo what undo can still give back; anything else re-applies below
        cur = replay.rewound_at(d)
        cur = last if cur is None else cur
        if n <= cur:  # count=0 would mean "all of them"
            self.refresh_steps(force=True)
            return
        if self._blocked():  # the AI may have started during the redo above
            self.refresh_steps(force=True)
            return
        self.status.setText("re-applying steps %d-%d..." % (cur + 1, n))
        QtWidgets.QApplication.processEvents()
        try:
            r = core.replay_apply(count=n - cur)
        except Exception as e:
            r = {"ok": False, "error": str(e)}
        self.status.setText("")
        self._report_apply(r)
        if not r.get("ok", True):
            self._stop_play()
        self.refresh_steps(force=True)

    def _confirm_rebuild(self, d, n):
        self._stop_play()
        m = QtWidgets.QMessageBox.question(
            self, "Rebuild step %d" % n,
            "Undo can't go back to step %d (the file was reopened, or the step is older than the last 50 "
            "changes).\n\nRebuild the model from the recorded "
            "steps? The model is cleared and steps 1-%d are run again; later steps wait to be re-applied. "
            "A copy of the current model is saved first." % (n, n),
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.Cancel, QtWidgets.QMessageBox.Yes)
        return m == QtWidgets.QMessageBox.Yes

    def _stop_play(self):
        self.play_timer.stop()
        self.b_play.setText("Play")

    def toggle_play(self):
        if self.play_timer.isActive():
            self.play_timer.stop()
            self.b_play.setText("Play")
            return
        if self.proc is not None or self.waiting:
            self.say("tool", "the AI is working on the model; Play waits until it is done")
            return
        self.play_doc = self._doc()
        if self.slider.value() >= self.slider.maximum():
            self.goto(0)
        self.b_play.setText("Pause")
        self.play_timer.start()

    def _play_tick(self):
        if self.busy:
            return
        if self._doc() is not self.play_doc or self.proc is not None or self.waiting:
            self._stop_play()
            return
        if self._blocked():
            return
        if self.slider.value() >= self.slider.maximum():
            self._stop_play()
            return
        self.goto(self.slider.value() + 1)

    def change_step(self):
        d = self._doc()
        n = self.slider.value()
        st = replay.steps(d) if d else []
        s = next((x for x in st if x["n"] == n), None)
        if s is None:
            self.say("tool", "move the slider to a step that changed the model, then click Edit")
            return
        what = (s["result"].get("summary") or "")[:80]
        self.input.setPlainText("Change step %d (%s: %s): " % (n, s["tool"], what))
        self.input.setFocus()
        c = self.input.textCursor()
        c.movePosition(QtGui.QTextCursor.End)
        self.input.setTextCursor(c)

    def apply_later(self):
        d = self._doc()
        if d is None or self.proc is not None:
            return
        self._stop_play()
        self.goto(self.slider.maximum())

    def _report_apply(self, r):
        if r.get("ok", True):
            msg = _esc(r.get("summary", ""))
            for c in r.get("changed", []):
                msg += "<br>&bull; %s: %s &rarr; %s" % (c["tool"], _esc(c["before"] or ""), _esc(c["now"] or ""))
            self.say("tool", msg)
        else:
            self.say("error", _esc(r.get("error", "")) + "<br>" + _esc(r.get("hint", "")))


GATE_SECONDS = 30


def sig_of(st):
    return (st.get("stage"), st.get("note"), st.get("t"))


def _esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _md(text):
    """The AI writes Markdown (bold, lists, tables): show it formatted, not as ** and | characters."""
    doc = QtGui.QTextDocument()
    doc.setMarkdown(text or "")
    html = doc.toHtml()
    i, j = html.find("<body"), html.rfind("</body>")
    if i < 0 or j < 0:
        return _html(text)
    return html[html.find(">", i) + 1:j]


def _tool_line(name, inp, cmd):
    """One short line per AI action: the fcad tool and its main arguments, or that it looked at a picture."""
    if name == "Read" and str(inp.get("file_path", "")).endswith(".png"):
        return "looked at the model picture"
    c = str(cmd).replace("~/workarea/ai-cad/aibridge/client/", "")
    return c if len(c) <= 110 else c[:107] + "..."


def _html(text):
    return _esc(text).replace("\n", "<br>")


def _result_line(content, with_status=False):
    if isinstance(content, list):
        content = " ".join(c.get("text", "") for c in content if isinstance(c, dict))
    s = str(content or "").strip()
    try:
        r = json.loads(s.splitlines()[0])
        line, failed = r.get("summary") or r.get("error") or "", r.get("ok") is False  # bare JSON: nothing to show
    except (ValueError, IndexError, AttributeError):
        first = s.splitlines()[0] if s else ""
        line, failed = ("" if first.endswith(".png") or not first else first), first.startswith("Exit code")
    return (line, failed) if with_status else line


PARAM = "User parameter:BaseApp/Preferences/Mod/AIBridge"


def _want_visible():
    return FreeCAD.ParamGet(PARAM).GetBool("PanelVisible", True)


def show():
    global _dock
    mw = Gui.getMainWindow()
    if _dock is None:
        _warm()
        _dock = QtWidgets.QDockWidget("AI", mw)
        _dock.setObjectName("AIBridgeChat")
        _dock.setWidget(Chat())
        mw.addDockWidget(QtCore.Qt.RightDockWidgetArea, _dock)
        _dock.setMinimumWidth(260)
        QtCore.QTimer.singleShot(300, lambda: mw.resizeDocks([_dock], [380], QtCore.Qt.Horizontal))
        _add_toggle(mw)
    if _want_visible():
        _dock.show()
        _dock.raise_()
    else:
        _dock.hide()
    # FreeCAD's overlay manager / layout restore can take the dock out of the right area after start-up
    for ms in (1500, 4000, 8000):
        QtCore.QTimer.singleShot(ms, _ensure_docked)
    return _dock


def _add_toggle(mw):
    """Cmd+Shift+A and an AI button in the status bar hide/show the panel; the choice survives restarts."""
    act = _dock.toggleViewAction()
    act.setText("AI panel")
    act.setShortcut(QtGui.QKeySequence("Ctrl+Shift+A"))
    act.setShortcutContext(QtCore.Qt.ApplicationShortcut)
    act.setToolTip("Show or hide the AI panel (Cmd+Shift+A)")
    mw.addAction(act)
    btn = QtWidgets.QToolButton()
    btn.setDefaultAction(act)
    btn.setText("AI")
    btn.setAutoRaise(True)
    btn.setObjectName("AIBridgeToggle")
    mw.statusBar().addPermanentWidget(btn)
    view = next((m for m in mw.menuBar().findChildren(QtWidgets.QMenu) if m.title().replace("&", "") == "View"), None)
    if view is not None:
        view.addAction(act)
    _dock.visibilityChanged.connect(_remember)


def _remember(_visible):
    # visibilityChanged also fires when another tab covers the dock; store what the user chose (closed or open)
    QtCore.QTimer.singleShot(0, lambda: FreeCAD.ParamGet(PARAM).SetBool("PanelVisible", not _dock.isHidden()))


def _ensure_docked():
    mw = Gui.getMainWindow()
    if _dock is None or not _want_visible():
        return
    if _dock.isVisible() and mw.dockWidgetArea(_dock) == QtCore.Qt.RightDockWidgetArea:
        return
    mw.removeDockWidget(_dock)
    mw.addDockWidget(QtCore.Qt.RightDockWidgetArea, _dock)
    _dock.setVisible(True)
    _dock.raise_()
    mw.resizeDocks([_dock], [380], QtCore.Qt.Horizontal)
