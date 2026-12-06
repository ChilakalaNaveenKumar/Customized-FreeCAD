"""Review 2026-12-06, hybrid IFC save through the dialog path (ifc_observer.save): an IFC path chosen after the
FCStd was written must reach the FCStd on disk. The window document and the file dialog are replaced by stand-ins;
the export dialog, the real file dialog and the 100 ms timer are not run. Run with freecadcmd."""
import os, sys, types, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
bad = []
TMP = tempfile.mkdtemp(prefix="rv_fcpy_save_")


def check(c, m, extra=None):
    print(("ok   " if c else "FAIL ") + m + ("" if c or extra is None else "  -> %s" % (extra,)))
    sys.stdout.flush()
    if not c:
        bad.append(m)


from nativeifc import ifc_tools, ifc_observer, ifc_viewproviders

obs = ifc_observer.ifc_observer.__new__(ifc_observer.ifc_observer)  # __init__ needs the window


class GuiDoc:
    """what the observer and obj.ViewObject use of the window's document; there are no view objects"""

    def __init__(self, modified):
        self.Modified = modified

    def getObject(self, name):
        return None


def make(name, nprojects=1, path=None):
    """a saved FCStd with modified IFC projects; returns (doc, projects, FCStd path)"""
    d = FreeCAD.newDocument(name)
    projects = []
    for _ in range(nprojects):
        p = ifc_tools.create_document_object(d, silent=True)
        if path:
            p.IfcFilePath = path
        p.Modified = True
        projects.append(p)
    d.recompute()
    fc = os.path.join(TMP, name + ".FCStd")
    d.saveAs(fc)
    return d, projects, fc


def dialog_save(doc, gdoc, pick):
    """ifc_observer.save() as the window runs it after a save, with "ask before saving" off. pick stands in for
    the file dialog (ifc_viewproviders.get_filepath). Returns the projects pick was asked for."""
    asked = []

    def get_filepath(project):
        asked.append(project.Name)
        sf = pick(project)
        if sf:
            project.IfcFilePath = sf
        return sf

    gui = types.ModuleType("FreeCADGui")
    gui.getDocument = lambda name: gdoc
    params = ifc_observer.params
    old = (sys.modules.get("FreeCADGui"), FreeCAD.GuiUp, ifc_viewproviders.get_filepath, params.GetBool("AskBeforeSaving", True))
    sys.modules["FreeCADGui"], FreeCAD.GuiUp, ifc_viewproviders.get_filepath = gui, 1, get_filepath
    params.SetBool("AskBeforeSaving", False)
    FreeCAD.addDocumentObserver(obs)
    try:
        obs.docname = doc.Name
        obs.save()
    finally:
        FreeCAD.removeDocumentObserver(obs)
        FreeCAD.GuiUp, ifc_viewproviders.get_filepath = old[1], old[2]
        if old[0] is None:
            del sys.modules["FreeCADGui"]
        else:
            sys.modules["FreeCADGui"] = old[0]
        params.SetBool("AskBeforeSaving", old[3])
    return asked


def on_disk(doc, fc, names):
    """closes the document and reads the projects back from the FCStd: {name: (IfcFilePath, Modified)}"""
    FreeCAD.closeDocument(doc.Name)
    d2 = FreeCAD.openDocument(fc)
    got = {n: (d2.getObject(n).IfcFilePath, d2.getObject(n).Modified) for n in names}
    FreeCAD.closeDocument(d2.Name)
    return got


def stat(path):
    st = os.stat(path)
    return st.st_mtime_ns, st.st_size


try:
    # A: no IFC path yet, FCStd just saved and clean -> path chosen in the dialog must be in the FCStd
    d, (p,), fc = make("RvSaveNewPath")
    name = p.Name
    ifc = os.path.join(TMP, "new_path.ifc")
    gdoc = GuiDoc(False)
    asked = dialog_save(d, gdoc, lambda project: ifc)
    check(asked == [name] and os.path.exists(ifc) and os.path.getsize(ifc) > 100, "new path: the IFC file is written to the chosen path", asked)
    check(p.IfcFilePath == ifc and p.Modified is False, "new path: the open project holds the path and is marked saved", (p.IfcFilePath, p.Modified))
    check(not hasattr(obs, "docname"), "new path: writing the FCStd again does not start another IFC save")
    disk = on_disk(d, fc, [name])
    check(disk == {name: (ifc, False)}, "new path: the FCStd on disk holds the IFC path and Modified=False", disk)
    check(gdoc.Modified is False, "new path: the document is clean, and the file on disk matches it")

    # B: the file dialog is cancelled -> nothing written, the project is still unsaved
    d, (p,), fc = make("RvSaveCancel")
    before = stat(fc)
    gdoc = GuiDoc(False)
    asked = dialog_save(d, gdoc, lambda project: None)
    check(asked == [p.Name] and p.Modified is True and not p.IfcFilePath, "cancelled: the project stays unsaved and without a path", (asked, p.Modified, p.IfcFilePath))
    check(stat(fc) == before and gdoc.Modified is False, "cancelled: the FCStd is not written again and the document stays clean")
    FreeCAD.closeDocument(d.Name)

    # C: the document already had unsaved changes -> its modified flag is left alone, no extra FCStd save
    d, (p,), fc = make("RvSaveDirty")
    before = stat(fc)
    ifc = os.path.join(TMP, "dirty.ifc")
    gdoc = GuiDoc(True)
    dialog_save(d, gdoc, lambda project: ifc)
    check(gdoc.Modified is True and p.IfcFilePath == ifc and os.path.exists(ifc), "unsaved document: stays marked as changed, IFC written")
    check(stat(fc) == before, "unsaved document: the FCStd is not written behind the user's back")
    FreeCAD.closeDocument(d.Name)

    # D: the path is known -> no file dialog, no second FCStd save, document clean (#16410)
    ifc = os.path.join(TMP, "known.ifc")
    d, (p,), fc = make("RvSaveKnown", path=ifc)
    before = stat(fc)
    gdoc = GuiDoc(False)
    asked = dialog_save(d, gdoc, lambda project: os.path.join(TMP, "never.ifc"))
    check(asked == [] and os.path.exists(ifc) and p.Modified is False, "known path: saved without asking", asked)
    check(stat(fc) == before and gdoc.Modified is False, "known path: the FCStd is not written again and the document is clean")
    FreeCAD.closeDocument(d.Name)

    # E: two projects, one path chosen and one cancelled -> one more FCStd save, each asked once
    d, (p1, p2), fc = make("RvSaveTwo", nprojects=2)
    ifc = os.path.join(TMP, "two.ifc")
    gdoc = GuiDoc(False)
    n1, n2 = p1.Name, p2.Name
    asked = dialog_save(d, gdoc, lambda project: ifc if project.Name == n1 else None)
    check(sorted(asked) == sorted([n1, n2]) and not hasattr(obs, "docname"),
          "two projects: each is asked once, writing the FCStd again does not queue another IFC save", (asked, hasattr(obs, "docname")))
    check(p1.Modified is False and p2.Modified is True, "two projects: only the one with a file is marked saved", (p1.Modified, p2.Modified))
    disk = on_disk(d, fc, [n1, n2])
    check(disk == {n1: (ifc, False), n2: ("", True)}, "two projects: the FCStd on disk holds the chosen path", disk)
except Exception as e:
    import traceback
    traceback.print_exc()
    check(False, "hybrid save tests run", repr(e))

_harness.summary(bad, "FAILED: %s" % bad)
