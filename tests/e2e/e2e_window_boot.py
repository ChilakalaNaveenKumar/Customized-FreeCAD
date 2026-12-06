"""Run by the test's own FreeCAD window at start (given on its command line by run_e2e.sh): adds one read-only
tool, e2e_probe, so the test can ask the window what it holds without making a timeline step."""
import FreeCAD
import FreeCADGui
from aibridge.registry import tool


@tool("e2e_probe", "test-only: run Python in this window, no transaction and no step; set result=...", mutates=False)
def e2e_probe(code):
    ns = {"App": FreeCAD, "Gui": FreeCADGui, "doc": FreeCAD.ActiveDocument}
    exec(code, ns)
    return {"summary": "probed", "result": ns.get("result")}
