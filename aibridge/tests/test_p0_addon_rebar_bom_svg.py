"""Phase 0 add-on fix: Reinforcement bill of material SVG with RebarsTotalLength as the first column (PIT-P1712). Run with freecadcmd."""
import os, sys
from collections import OrderedDict
from xml.etree import ElementTree
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
bad = []


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


import Arch, Part, Sketcher
from FreeCAD import Vector
from BillOfMaterial.BillOfMaterial_SVG import makeBillOfMaterialSVG

d = FreeCAD.newDocument("P0Rebar")
beam = Arch.makeStructure(length=400, width=3000, height=400)
sk = d.addObject("Sketcher::SketchObject", "RebarSketch")
sk.addGeometry(Part.LineSegment(Vector(0, 100, 0), Vector(0, 2900, 0)))
d.recompute()
rebar = Arch.makeRebar(beam, sk, diameter=16, amount=4, offset=40)
rebar.Mark = "1"
d.recompute()
check("Invalid" not in rebar.State, "test rebar built (state %s)" % rebar.State)

heads = [("RebarsTotalLength", "Total Length in m"), ("Mark", "Mark"), ("RebarsCount", "No. of Rebars"),
         ("Diameter", "Diameter in mm"), ("RebarLength", "Length in m/piece")]
kw = dict(column_units={"Diameter": "mm", "RebarLength": "m", "RebarsTotalLength": "m"}, font_family="DejaVu Sans",
          font_filename="DejaVuSans.ttf", font_size=5, column_width=60, row_height=10, rebar_objects=[rebar],
          reinforcement_group_by="Mark", return_svg_only=True)
for name, order in (("first", heads), ("last", heads[1:] + heads[:1]), ("middle", heads[1:3] + heads[:1] + heads[3:])):
    try:
        svg = makeBillOfMaterialSVG(column_headers=OrderedDict(order), **kw)
        txt = ElementTree.tostring(svg, encoding="unicode")
        check("Total Weight in Kg/Diameter" in txt and "Total length in m/Diameter" in txt,
              "RebarsTotalLength %s: SVG made with the totals rows" % name)
        xs = [r.get("x") for r in svg.iter("rect")]
        check(all(x is not None and float(x) >= 0 for x in xs), "RebarsTotalLength %s: every cell has a number for x" % name)
    except Exception as e:
        check(False, "RebarsTotalLength %s: %r" % (name, e))

_harness.summary(bad, "FAILED: %s" % bad)
