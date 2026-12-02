import os
exec(open(os.path.expanduser("~/workarea/ai-cad/humantest/common.py")).read())
from aibridge.registry import tool, doc
from aibridge import units

@tool("mkbox", "test-only: add a Part box")
def mkbox(name="Box", length="1m"):
    b = doc().addObject("Part::Box", name)
    b.Length = units.length(length)
    FreeCADGui.SendMsgToActiveView("ViewFit")
    return {"summary": "box " + b.Label}
ready("aibridge core")
