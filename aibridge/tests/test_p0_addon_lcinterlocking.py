"""Phase 0 add-on fixes for LCInterlocking: no eval on saved text (OUR-KG-23), flexible tabs (PIT-P1666), _allowed typos (PIT-P1670). Run with freecadcmd."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
bad = []


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


import json, tempfile
from lasercut.material import MaterialProperties
from lasercut.tabproperties import TabProperties
from lasercut.hingesproperties import HingesProperties, GlobalLivingMaterialProperties
from lasercut.boxproperties import TopBottomProperties
from lasercut.roundedboxproperties import RoundedBoxProperties
import lasercut.flextab as flextab

# propertieslist imports the window module names; give freecadcmd a stand-in for the import only
_stub = not hasattr(FreeCAD, "Gui")
if _stub:
    FreeCAD.Gui = object()
from panel.propertieslist import PropertiesList
if _stub:
    del FreeCAD.Gui

import Part
d = FreeCAD.newDocument("P0LC")
box = d.addObject("Part::Feature", "Panel")
box.Shape = Part.makeBox(50, 40, 3)


def bare(cls, **kw):  # Tab/Hinges constructors need picked faces; build the saved form directly
    o = cls.__new__(cls)
    o.obj_class = cls.__name__
    o.__dict__.update(kw)
    return o


pl = PropertiesList()
pl.append(MaterialProperties(freecad_object=box, thickness=3.0, name="m"))
pl.append(bare(TabProperties, tabs_width=7.0))
pl.append(bare(HingesProperties, nb_link=4))
state = pl.__getstate__()
back = PropertiesList.__new__(PropertiesList)
back.__setstate__(state)
check([type(o).__name__ for o in back.lst] == ["MaterialProperties", "TabProperties", "HingesProperties"],
      "saved lists load back with their classes")
check(back.lst[0].thickness == 3.0 and back.lst[1].tabs_width == 7.0 and back.lst[2].nb_link == 4, "values survive the round trip")

marker = os.path.join(tempfile.mkdtemp(), "ran")
evil = json.dumps([{"obj_class": "open(%r, 'w').close() or MaterialProperties" % marker, "thickness": 1}])
try:
    PropertiesList.__new__(PropertiesList).__setstate__(evil)
    check(False, "crafted class text is refused")
except ValueError:
    check(True, "crafted class text is refused")
check(not os.path.exists(marker), "crafted class text did not run")

check(TopBottomProperties(height_shift=5.0).height_shift == 5.0, "TopBottomProperties takes height_shift")
check("arc_length" in HingesProperties._allowed and "rotation_vector" in HingesProperties._allowed,
      "HingesProperties allows arc_length and rotation_vector")
g = GlobalLivingMaterialProperties(freecad_object=box, freecad_object_label="L", generate_solid=False)
check(getattr(g, "freecad_object_label", None) == "L" and g.generate_solid is False,
      "GlobalLivingMaterialProperties takes freecad_object_label and generate_solid")
check(RoundedBoxProperties(cut=2).cut == 2, "RoundedBoxProperties keeps cut")
check(RoundedBoxProperties().cut == 0, "RoundedBoxProperties default cut is 0")

m = MaterialProperties(freecad_object=box, thickness=3.0, thickness_tolerance=0.1, laser_beam_diameter=0.2)
for fn in (flextab.make_rounded_shape, flextab.make_rounded_shape_for_groove, flextab.make_flex_slot):
    try:
        s = fn(m, m, 10.0, 0.0)
        check(s.isValid() and 0 < s.Volume < 1e4 and s.BoundBox.DiagonalLength < 100,
              "%s gives a small closed solid (volume %.1f)" % (fn.__name__, s.Volume))
    except Exception as e:
        check(False, "%s: %r" % (fn.__name__, e))

_harness.summary(bad, "FAILED: %s" % bad)
