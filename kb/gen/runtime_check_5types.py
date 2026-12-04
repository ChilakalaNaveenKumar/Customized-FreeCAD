# Runtime property dump of 5 types, to cross-check build_knowledge.py. Run with freecadcmd under the lock (BUILD_BRIEF).
import os
import json, FreeCAD
out = {}
d = FreeCAD.newDocument("x")
def dump(key, o):
    out[key] = {p: {"type": o.getTypeIdOfProperty(p),
                    "enum": (o.getEnumerationsOfProperty(p) if o.getTypeIdOfProperty(p).endswith("Enumeration") else None)}
                for p in o.PropertiesList}
try:
    import Arch; dump("Arch::Stairs", Arch.makeStairs(length=3000, width=1000, height=3000, steps=15))
except Exception as e: out["Arch::Stairs"] = str(e)
try:
    import Draft; dump("Draft::Wire", Draft.make_wire([FreeCAD.Vector(0,0,0), FreeCAD.Vector(1,0,0), FreeCAD.Vector(1,1,0)]))
except Exception as e: out["Draft::Wire"] = str(e)
dump("Part::Box", d.addObject("Part::Box", "B"))
b = d.addObject("PartDesign::Body", "Body"); dump("PartDesign::Pad", b.newObject("PartDesign::Pad", "Pad"))
try:
    import ObjectsFem; dump("Fem::ConstraintBodyHeatSource", ObjectsFem.makeConstraintBodyHeatSource(d))
except Exception as e: out["Fem::ConstraintBodyHeatSource"] = str(e)
open(os.path.expanduser("~/workarea/ai-cad/aibridge/kb/gen/runtime_check_5types.json"), "w").write(json.dumps(out))
print("RTDONE", len(out))
