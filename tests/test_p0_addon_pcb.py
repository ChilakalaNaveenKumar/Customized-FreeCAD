"""Phase 0 add-on fixes for pcb: no eval on zip/database text (PIT-P1867) and no shadowing of FreeCAD's OpenSCAD2Dgeom or
of another SQLAlchemy (KG-29). The .col colour reader is run in test_rv_addon_pcb_eval.py. Run with freecadcmd."""
import os, sys, tempfile, types, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
bad = []


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def norm(p):
    return os.path.normpath(p).replace("\\", "/")


import OpenSCAD2Dgeom
check("/Mod/OpenSCAD/" in norm(OpenSCAD2Dgeom.__file__), "OpenSCAD2Dgeom is FreeCAD's own: %s" % OpenSCAD2Dgeom.__file__)
import PCBboard, PCBdataBase, PCBfunctions
check("/pcb/" in norm(PCBboard.OpenSCAD2Dgeom.__file__) and PCBboard.OpenSCAD2Dgeom is not OpenSCAD2Dgeom,
      "pcb still uses its own copy: %s" % PCBboard.OpenSCAD2Dgeom.__file__)
pcb_dir = norm(os.path.dirname(PCBdataBase.__file__))
check(not os.path.exists(os.path.join(pcb_dir, "sqlalchemy")) and not os.path.exists(os.path.join(pcb_dir, "OpenSCAD2Dgeom.py")),
      "nothing named sqlalchemy or OpenSCAD2Dgeom.py is left in the pcb folder")
import sqlalchemy
vendor_on_path = [p for p in sys.path if norm(p).endswith("/pcb/_vendor")]
if "/pcb/_vendor/" in norm(sqlalchemy.__file__):
    check(norm(sys.path[-1]).endswith("/pcb/_vendor"), "bundled SQLAlchemy is used only as the last sys.path entry")
else:
    check("/pcb/" not in norm(sqlalchemy.__file__) and not vendor_on_path,
          "another SQLAlchemy wins and the bundled copy stays off sys.path: %s" % sqlalchemy.__file__)

# the database layer still works on the SQLAlchemy that was found
eng = PCBdataBase.create_engine("sqlite://")
PCBdataBase.Base.metadata.create_all(eng)
ses = PCBdataBase.sessionmaker(bind=eng)()
db = types.SimpleNamespace(session=ses, clearString=lambda v, errors="replace": v)
par = {"color": (1.0, 0.5, 0.0), "align": "center", "active": True, "display": "True", "x": 1, "y": 2, "z": 3,
       "rz": 0, "size": 1.27, "spin": "False"}
PCBdataBase.dataBase.addNewParam(db, 1, "Name", par)
rows = ses.query(PCBdataBase.modelsParam).all()
check(len(rows) == 1 and rows[0].display is True and rows[0].spin is False, "addNewParam stores display/spin from their text form")

tmp = tempfile.mkdtemp()
marker = os.path.join(tmp, "ran")
code = "open(%r, 'w').close() or True" % marker
PCBdataBase.dataBase.addNewParam(db, 1, "Evil", dict(par, display=code))
check(not os.path.exists(marker) and ses.query(PCBdataBase.modelsParam).count() == 1, "code in a display value is not run")


def backup(name, text):
    p = os.path.join(tmp, name)
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("dataFreeCAD_pcb", text)
    return p


dlg = types.SimpleNamespace()
ok = PCBfunctions.importScriptCopy.checkFile(dlg, backup("good.zip", str({"database": True, "parts": False, "settings": True})))
check(ok is True and dlg.importSettings == {"database": True, "parts": False, "settings": True}, "a database copy written by pcb still loads")
ok = PCBfunctions.importScriptCopy.checkFile(types.SimpleNamespace(), backup("evil.zip", "{'database': %s}" % code))
check(ok is False and not os.path.exists(marker), "code in a database copy is refused and not run")

src = open(os.path.join(pcb_dir, "PCBpartManaging.py"), encoding="utf-8").read()
import re
check(not re.search(r"(?<![\w.])eval\(", src), "PCBpartManaging has no eval left (not run: needs a window)")

_harness.summary(bad, "FAILED: %s" % bad)
