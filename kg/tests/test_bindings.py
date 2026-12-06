"""Binding chains end to end: Python name -> C++ implementation -> delegated C++ method, re-read in the real source.
usage: .venv/bin/python tests/test_bindings.py   (uses data/, or CADKG_DATA)"""
import re
import sqlite3

from _util import check, done, run_cli

from cadkg_lib import stale, store

db = sqlite3.connect(store.DB)

# (python name, binds kind, C++ implementation, its file, delegated C++ callee or None)
CHAINS = [
    ("App.Document.recompute", "pyi_method", "App::DocumentPy::recompute", "freecad/App/DocumentPyImp.cpp",
     "App::Document::recompute"),
    ("App.Document.addObject", "pyi_method", "App::DocumentPy::addObject", "freecad/App/DocumentPyImp.cpp",
     "App::Document::addObject"),
    ("App.DocumentObject.touch", "pyi_method", "App::DocumentObjectPy::touch", "freecad/App/DocumentObjectPyImp.cpp",
     "App::DocumentObject::touch"),
    ("App.newDocument", "methoddef", "App::Application::sNewDocument", "freecad/App/ApplicationPy.cpp",
     "App::Application::newDocument"),
    ("App.Console.PrintMessage", "methoddef", "Base::ConsoleSingleton::sPyMessage", "freecad/Base/Console.cpp", None),
    ("Gui.Selection.getSelection", "methoddef", "Gui::SelectionSingleton::sGetSelection",
     "freecad/Gui/Selection/Selection.cpp", "Gui::SelectionSingleton::getSelection"),
    ("Gui.Document.getObject", "pyi_method", "Gui::DocumentPy::getObject", "freecad/Gui/DocumentPyImp.cpp",
     "Gui::Document::getViewProviderByName"),
    ("Gui.activeDocument", "methoddef", "Gui::ApplicationPy::sActiveDocument", "freecad/Gui/ApplicationPy.cpp",
     "Gui::Application::activeDocument"),
    ("Control.showDialog", "pycxx_method", "Gui::TaskView::ControlPy::showDialog",
     "freecad/Gui/TaskView/TaskDialogPython.cpp", "Gui::ControlSingleton::showDialog"),
    ("Part.makeBox", "pycxx_module_function", "Part::Module::makeBox", "freecad/Mod/Part/App/AppPartPy.cpp", None),
    ("Part.Shape.read", "pyi_method", "Part::TopoShapePy::read", "freecad/Mod/Part/App/TopoShapePyImp.cpp",
     "Part::TopoShape::read"),
    ("Part.Shape.cut", "pyi_method", "Part::TopoShapePy::cut", "freecad/Mod/Part/App/TopoShapePyImp.cpp",
     "makeShape"),
    ("Part.Shape.ShapeType", "pyi_getter", "Part::TopoShapePy::getShapeType",
     "freecad/Mod/Part/App/TopoShapePyImp.cpp", "Part::TopoShape::getShape"),
    ("Mesh.Mesh.read", "pyi_method", "Mesh::MeshPy::read", "freecad/Mod/Mesh/App/MeshPyImp.cpp",
     "Mesh::MeshObject::load"),
    ("Mesh.createBox", "pycxx_module_function", "Mesh::Module::createBox", "freecad/Mod/Mesh/App/AppMeshPy.cpp",
     "Mesh::MeshObject::createCube"),
    ("Sketcher.SketchObject.addGeometry", "pyi_method", "Sketcher::SketchObjectPy::addGeometry",
     "freecad/Mod/Sketcher/App/SketchObjectPyImp.cpp", "Sketcher::SketchObject::addGeometry"),
    ("Sketcher.SketchObject.solve", "pyi_method", "Sketcher::SketchObjectPy::solve",
     "freecad/Mod/Sketcher/App/SketchObjectPyImp.cpp", "Sketcher::SketchObject::solve"),
]
# Python call sites: (file, text the call line must contain, bound API, allowed confidence)
CALLERS = [
    ("freecad/Mod/Draft/draftmake/make_sketch.py", "Part.makePolygon(", "Part.makePolygon", {"resolved"}),
    ("freecad/Mod/Draft/DraftGui.py", "FreeCADGui.Selection.getSelection()", "Gui.Selection.getSelection",
     {"resolved"}),
    ("freecad/Mod/Draft/DraftGui.py", "FreeCAD.ActiveDocument.recompute()", "App.Document.recompute", {"inferred"}),
    ("freecad/Mod/Draft/draftobjects/draftlink.py", "obj.Shape.isNull()", "Part.Shape.isNull", {"inferred"}),
    ("freecad/Mod/BIM/ArchSite.py", ".Shape.cut(", "Part.Shape.cut", {"inferred"}),
    ("freecad/Mod/BIM/ArchFence.py", "Part.makeBox(", "Part.makeBox", {"resolved"}),
    ("freecad/Mod/BIM/ArchSite.py", "Part.makeBox(", "Part.makeBox", {"resolved"}),
]


def lines(path, a, b):
    with open(stale.full_path(path), errors="replace") as fh:
        return fh.read().splitlines()[a - 1:b]


def node(qname, path=None):
    q = "SELECT id, path, line, end_line FROM nodes WHERE qname=? AND decl=0" + (" AND path=?" if path else "")
    return db.execute(q, (qname, path) if path else (qname,)).fetchone()


for py, kind, impl_q, impl_file, callee_q in CHAINS:
    impl = node(impl_q, impl_file)
    check(impl is not None, "%s: implementation node %s in %s" % (py, impl_q, impl_file))
    if impl is None:
        continue
    iid, _, line, end = impl
    e = db.execute("SELECT conf, kind FROM edges WHERE src=? AND dst=? AND type='binds'", ("py:" + py, iid)).fetchone()
    check(e == ("declared", kind), "%s -binds[%s]-> %s (got %s)" % (py, kind, impl_q, e))
    head = " ".join(lines(impl_file, line, min(end, line + 3)))
    owner, meth = impl_q.split("::")[-2:]
    check(re.search(r"\b%s\s*::\s*%s\s*\(" % (owner, meth), head) or re.search(r"\b%s\s*\(" % meth, head),
          "%s: source line %s:%d defines %s::%s" % (py, impl_file, line, owner, meth))
    back = db.execute("SELECT src FROM edges WHERE dst=? AND type='binds'", (iid,)).fetchall()
    check(("py:" + py,) in back, "%s: reachable backwards from %s" % (py, impl_q))
    if callee_q:
        row = db.execute("SELECT e.line, e.conf, n.path FROM edges e JOIN nodes n ON n.id=e.dst "
                         "WHERE e.src=? AND e.type='calls' AND n.qname=?", (iid, callee_q)).fetchone()
        check(row is not None and row[1] == "resolved", "%s: %s -calls-> %s (got %s)" % (py, impl_q, callee_q, row))
        if row:
            src_line = lines(impl_file, row[0], row[0])[0]
            check(callee_q.split("::")[-1] + "(" in src_line.replace(" (", "("),
                  "%s: source %s:%d calls %s: %s" % (py, impl_file, row[0], callee_q, src_line.strip()[:70]))
            out = run_cli("path", "py:" + py, callee_q)
            check("-binds->" in out and "-calls->" in out and "forward edges only" in out,
                  "%s: `cadkg path` walks binds then calls to %s" % (py, callee_q))

for path, text, api, confs in CALLERS:
    rows = db.execute("SELECT e.line, e.conf FROM edges e JOIN nodes s ON s.id=e.src WHERE s.path=? AND e.dst=? "
                      "AND e.type='calls'", (path, "py:" + api)).fetchall()
    hit = [(ln, conf) for ln, conf in rows if text in lines(path, ln, ln)[0]]
    check(bool(hit) and {c for _, c in hit} <= confs,
          "%s calls %s at a line containing %r with confidence in %s (got %s)" % (path, api, text, confs, hit[:3]))

# guessed edges never claim to be resolved or declared; binds are always declared
bad = db.execute("SELECT count(*) FROM edges WHERE type='binds' AND conf!='declared'").fetchone()[0]
check(bad == 0, "every binds edge is declared (%d are not)" % bad)
bad = db.execute("SELECT count(*) FROM edges WHERE kind='unique_name' AND conf NOT IN ('guessed','inferred')").fetchone()[0]
check(bad == 0, "unique-name matches are marked guessed/inferred (%d are not)" % bad)
bad = db.execute("SELECT count(*) FROM edges e JOIN nodes s ON s.id=e.src JOIN nodes d ON d.id=e.dst WHERE e.type='calls' "
                 "AND s.path LIKE '%.py' AND d.kind IN ('method','function','class','struct') "
                 "AND d.path NOT LIKE '%.py'").fetchone()[0]
check(bad == 0, "no Python call jumps straight to a C++ node (%d do)" % bad)

out = run_cli("neighbors", "Part.Shape.cut", "--type", "binds", "--type", "calls")
check("→ binds" in out and "Part::TopoShapePy::cut" in out and "← calls" in out, "`neighbors` shows binds and callers")
out = run_cli("neighbors", "Part::TopoShapePy::read", "--dir", "in")
check("py_method Part.Shape.read" in out, "`neighbors --dir in` on the C++ side shows the Python name")
out = run_cli("subgraph", "Part.makeBox", "--depth", "1", "--limit", "400")
check("-binds-> method Part::Module::makeBox" in out, "`subgraph` walks binds")
out = run_cli("path", "freecad/Mod/BIM/ArchFence.py", "Part::Module::makeBox")
check("-calls-> py_function Part.makeBox" in out and "-binds->" in out, "`path` from a Python file to the C++ function")
out = run_cli("stats")
check("binding edges" in out and "unresolved calls by reason" in out and "resolved" in out, "`stats` shows the new counts")
done()
