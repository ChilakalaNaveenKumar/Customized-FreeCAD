"""kb/gen/x_commands.py with a stand-in for the GUI module (the real run needs the window): the progress log's
folder is created, a workbench that fails to activate is recorded and the run goes on, commands are dumped."""
import importlib.util, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); import _harness
import FreeCAD
spec = importlib.util.spec_from_file_location("rv_x_commands", os.path.join(HERE, "..", "kb", "gen", "x_commands.py"))
xc = importlib.util.module_from_spec(spec); spec.loader.exec_module(xc)
bad = []


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


class WB:
    def getToolbarItems(self):
        return {"Tools": ["Part_Box", "Std_New"]}

    def listMenus(self):
        return ["&File"]


class Cmd:
    def __init__(self, name):
        self.name = name

    def getInfo(self):
        return {"menuText": "Box →", "toolTip": "Makes a box", "pixmap": "Part_Box"}

    def getShortcut(self):
        return "B"

    def isActive(self):
        return bool(Gui.Selection.sel) if self.name == "Part_Box" else True


class Sel:
    sel = []

    def clearSelection(self):
        Sel.sel = []

    def addSelection(self, doc, obj):
        Sel.sel = [(doc, obj)]


class Gui:
    Selection = Sel()

    class Command:
        @staticmethod
        def get(name):
            if name == "Std_Broken":
                raise RuntimeError("no such command")
            return Cmd(name)

    @staticmethod
    def listWorkbenches():
        return {"PartWorkbench": None, "BadWorkbench": None, "AutoCADFeelWorkbench": None}

    @staticmethod
    def activateWorkbench(n):
        if n == "BadWorkbench":
            raise RuntimeError("cannot load")

    @staticmethod
    def getWorkbench(n):
        return WB()

    @staticmethod
    def listCommands():
        return ["Part_Box", "Std_New", "Std_Broken", "Std_Expressions"]


tmp = os.path.join(tempfile.mkdtemp(), "not", "made", "yet")
os.environ["KB_TMP"] = tmp
xc.note("first line")
prog = os.path.join(tmp, "prog.txt")
check(os.path.exists(prog) and open(prog).read() == "first line\n", "note() creates the progress folder and writes the line")
res = xc.collect(FreeCAD, Gui)
check("fatal" not in res, "the dump runs to the end: %s" % res.get("fatal"))
check(res["workbenches"].get("BadWorkbench") == {"error": "cannot load"}, "a workbench that fails to activate is recorded")
check(res["workbenches"]["PartWorkbench"]["toolbars"] == {"Tools": ["Part_Box", "Std_New"]} and "AutoCADFeelWorkbench" not in res["workbenches"],
      "toolbars are dumped and the hanging workbench is skipped")
c = res["commands"]
check(c["Part_Box"]["active"] == {"nosel": False, "sel": True} and c["Part_Box"]["shortcut"] == "B" and c["Part_Box"]["menuText"] == "Box ?",
      "a command's text, shortcut and selection need are dumped: %s" % c["Part_Box"])
check(c["Std_Broken"]["active"] == {"nosel": None, "sel": None}, "a command that cannot be read is still listed")
check(c["Std_Expressions"]["active"] == {}, "the command known to hang is not probed")
lines = open(prog).read().split("\n")
check("wb BadWorkbench" in lines and "newdoc" in lines and "cmd Std_Broken" in lines, "progress names each workbench and command")
FreeCAD.closeDocument("kb")
_harness.summary(bad, "FAILED: %s" % bad)
