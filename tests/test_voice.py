import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
from aibridge import voice as v
F = []
def check(n, c, d=""):
    print(("PASS " if c else "FAIL ") + n, d); c or F.append(n)

check("partial", v.parse_line(b'{"partial": "make a wall"}\n') == {"partial": "make a wall"})
check("final str", v.parse_line('{"final":"hi"}') == {"final": "hi"})
check("error", v.parse_line(b'{"error":"no","code":"mic_denied"}')["code"] == "mic_denied")
check("noise", v.parse_line(b"2026-12-02 listen[123] some log") is None)
check("bad json", v.parse_line(b'{"partial": ') is None)
check("unknown key", v.parse_line(b'{"foo": 1}') is None)
check("non-dict", v.parse_line(b'["partial"]') is None)
check("utf8", v.parse_line('{"final":"café 4′"}'.encode()) == {"final": "café 4′"})

b = v.LineBuffer()
got = b.feed(b'{"status":"listening"}\n{"partial":"a w')
check("split chunk holds rest", got == [{"status": "listening"}] and b.rest == b'{"partial":"a w')
got = b.feed(b'all"}\nnoise\n{"final":"a wall"}\n')
check("split chunk joins", got == [{"partial": "a wall"}, {"final": "a wall"}], got)
check("buffer empty", b.rest == b"")

check("send it", v.split_send("Make the roof steeper, send it.") == ("Make the roof steeper", True))
check("and send", v.split_send("add a door and send") == ("add a door", True))
check("Send!", v.split_send("Two windows. Send!") == ("Two windows", True))
check("no send", v.split_send("send the wall up 2 m") == ("send the wall up 2 m", False))
check("resend not send", v.split_send("please resend") == ("please resend", False))
check("only send", v.split_send("Send it") == ("", True))
check("empty", v.split_send("") == ("", False))

check("fix mic", "Privacy &amp; Security &gt; Microphone" in v.error_html({"error": "x", "code": "mic_denied"}))
check("fix speech", "Speech Recognition" in v.error_html({"error": "x", "code": "speech_not_determined"}))
check("no fix", v.error_html({"error": "boom"}) == "Voice input: boom")
check("helper path", v.HELPER.endswith("aibridge/voice/listen"), v.HELPER)

# helper process, dry mode: no mic, no permission prompt
if os.access(v.HELPER, os.X_OK):
    import subprocess
    out = subprocess.run([v.HELPER, "--dry"], stdin=subprocess.DEVNULL, capture_output=True, timeout=10).stdout
    msgs = v.LineBuffer().feed(out)
    check("dry run lines", [list(m)[0] if "status" not in m else "status" for m in msgs] == ["status", "partial", "final"], msgs)
    st = v.LineBuffer().feed(subprocess.run([v.HELPER, "--check"], capture_output=True, timeout=10).stdout)
    check("check reports permissions", st and "speech" in st[0] and "microphone" in st[0], st)
    if st and "authorized" not in (st[0].get("speech"), st[0].get("microphone")):
        out = subprocess.run([v.HELPER, "--no-prompt"], stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
        msgs = v.LineBuffer().feed(out.stdout)
        check("missing permission is a JSON error", out.returncode == 2 and msgs and msgs[-1].get("code", "").endswith(
            "not_determined") and "Speech Recognition" in v.error_html(msgs[-1]), (out.returncode, msgs))
else:
    _harness.skip("helper process checks: %s is not built" % v.HELPER)

# panel wiring on an offscreen Qt app with a stand-in chat (no FreeCAD GUI)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide import QtCore, QtWidgets
except ImportError:
    QtCore = None
if QtCore and os.access(v.HELPER, os.X_OK):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    class FakeChat(QtWidgets.QWidget):
        def __init__(self):
            super().__init__()
            lay = QtWidgets.QVBoxLayout(self)
            self.input = QtWidgets.QPlainTextEdit()
            lay.addWidget(self.input)
            row = QtWidgets.QHBoxLayout()
            self.status = QtWidgets.QLabel()
            self.send_btn = QtWidgets.QPushButton("Send")
            self.sent, self.said = [], []
            row.addWidget(self.status)
            row.addWidget(self.send_btn)
            lay.addLayout(row)
        def send(self):
            self.sent.append(self.input.toPlainText())
        def say(self, who, html):
            self.said.append((who, html))

    def run_take(chat, voice, args):
        voice.args = args
        voice.start()
        t = QtCore.QElapsedTimer(); t.start()
        while voice.listening() and t.elapsed() < 8000:
            app.processEvents(QtCore.QEventLoop.AllEvents, 50)
        app.processEvents()

    chat = FakeChat()
    vo = v.attach(chat)
    row = v._find_layout(chat.layout(), chat.send_btn)
    check("button left of Send", row.indexOf(vo.btn) == row.indexOf(chat.send_btn) - 1)
    chat.input.setPlainText("my draft")
    run_take(chat, vo, ["--dry"])
    check("final kept in input, after the typed draft", chat.input.toPlainText() == "my draft hello world" and not chat.sent, chat.input.toPlainText())
    check("button back to Speak", "Speak" in vo.btn.text())
    if st and "authorized" not in (st[0].get("speech"), st[0].get("microphone")):
        chat.input.setPlainText("draft 2")
        run_take(chat, vo, ["--no-prompt"])
        check("permission error shown, draft restored", chat.input.toPlainText() == "draft 2" and chat.said
              and "Privacy" in chat.said[-1][1], chat.said[-1:])
    vo.args = ["--dry"]
    vo.start()
    vo.stop()
    t = QtCore.QElapsedTimer(); t.start()
    while vo.listening() and t.elapsed() < 8000:
        app.processEvents(QtCore.QEventLoop.AllEvents, 50)
    check("stop ends the take", not vo.listening() and t.elapsed() < 2000, t.elapsed())
else:
    _harness.skip("panel wiring checks: %s" % ("PySide is missing" if not QtCore else "the helper is not built"))
_harness.summary(F, "FAILS: %s" % F)
