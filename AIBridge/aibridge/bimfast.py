"""Two BIM costs on every edit that nobody sees.

A storey (BuildingPart) reads the colour of every face inside it after each edit, only for an optional display cache
that is off; the storey itself draws just its level line and label. Its merged Shape stays: importers and tools read
it. A Site without terrain keeps a null Shape, and Part then draws it as the whole building again (links resolved),
re-meshed after every edit. Model, IFC and drawings are unchanged.
"""
import FreeCAD


def _wants_shape(obj):
    # the face colours feed only BIM's optional display cache; the auto-sized group box reads the shape
    vo = getattr(obj, "ViewObject", None)
    return vo is not None and (getattr(vo, "SaveInventor", False) or getattr(vo, "AutogroupAutosize", False))


def _patch_storey_view(cls):
    if getattr(cls, "_aib_fast", False):
        return
    up0 = cls.updateData

    def updateData(self, obj, prop):
        if prop == "Shape" and not _wants_shape(obj):
            return
        return up0(self, obj, prop)

    cls.updateData = updateData
    cls._aib_fast = True


def _patch_storey(cls):
    """BIM names every face and edge of a storey's merged shape again (99,000 names on a G+3 building); each undo
    step then kept ~70 MB of them. Same shape, same order, without the names: nothing refers to a storey's faces."""
    if getattr(cls, "_aib_plain", False):
        return
    ex0 = cls.execute

    def execute(self, obj):
        shapes, table = self.getShapes(obj)
        if not shapes:
            return ex0(self, obj)
        import Part
        pl = obj.Placement
        if obj.OnlySolids:
            shapes = [x for s in shapes for x in s.Solids]
        obj.Shape = Part.Compound(shapes)
        obj.Placement = pl
        obj.Area = self.getArea(obj)
        obj.MaterialsTable = table
        if obj.ViewObject:
            obj.ViewObject.Proxy.onChanged(obj.ViewObject, "AutoGroupBox")

    cls.execute = execute
    cls._aib_plain = True


def _patch_site(cls):
    if getattr(cls, "_aib_fast", False):
        return
    sx0 = cls.execute

    def execute(self, obj):
        t = getattr(obj, "Terrain", None)
        if not hasattr(obj, "Shape") or (t is not None and not t.Shape.isNull() and t.Shape.isValid()):
            return sx0(self, obj)
        # no terrain: BIM would set a null Shape, and that alone meshes the whole building inside it
        import Part
        pl = FreeCAD.Placement(obj.Placement)
        if obj.Shape.isNull() or obj.Shape.SubShapes:
            obj.Shape = Part.Compound([])  # not null: drawn as nothing, children are not expanded
        obj.Placement = pl
        self.computeAreas(obj)
        if FreeCAD.GuiUp and obj.ViewObject is not None and obj.ViewObject.Proxy is not None:
            obj.ViewObject.Proxy.updateDisplaymodeTerrainSwitches(obj.ViewObject)

    cls.execute = execute
    cls._aib_fast = True


def _patch_restore_constraints(cls):
    """BIM re-applies the sun date limits on a timer after a file opens; that alone marked the file as changed."""
    if getattr(cls, "_aib_rc", False):
        return
    rc0 = cls.restoreConstraints

    def restoreConstraints(self, vobj):
        gd = None
        try:
            import FreeCADGui
            gd = FreeCADGui.getDocument(vobj.Object.Document.Name)
        except Exception:
            pass
        was = gd.Modified if gd is not None else True
        try:
            return rc0(self, vobj)
        finally:
            if gd is not None and not was:
                gd.Modified = False

    cls.restoreConstraints = restoreConstraints
    cls._aib_rc = True


def install():
    import os
    if os.environ.get("AIBRIDGE_NO_BIMFAST"):  # A/B tests only
        return
    import ArchBuildingPart, ArchSite
    _patch_storey_view(ArchBuildingPart.ViewProviderBuildingPart)
    _patch_storey(ArchBuildingPart.BuildingPart)
    _patch_site(ArchSite._Site)
    if FreeCAD.GuiUp:
        for v in vars(ArchSite).values():
            if isinstance(v, type) and "restoreConstraints" in vars(v):
                _patch_restore_constraints(v)
    for d in FreeCAD.listDocuments().values():  # files opened before the add-on started
        refresh(d)


_BOUND = set()   # storeys already given the patched methods


def refresh(doc):
    """Objects made before install() keep their old methods (FreeCAD caches them): re-attach; rebuild only a Site
    still carrying the old whole-building shape, and only that Site. The file is not marked changed by this."""
    sites = []
    gd = None
    if FreeCAD.GuiUp:
        import FreeCADGui
        gd = FreeCADGui.getDocument(doc.Name)
    was = gd.Modified if gd is not None else None
    for o in doc.Objects:
        p = getattr(o, "Proxy", None)
        if type(p).__name__ == "BuildingPart" and (doc.Name, o.Name) not in _BOUND:
            _BOUND.add((doc.Name, o.Name))
            o.Proxy = p
        if type(p).__name__ != "_Site":
            continue
        _patch_site(type(p))
        o.Proxy = p
        t = getattr(o, "Terrain", None)
        if t is None and hasattr(o, "Shape") and (o.Shape.isNull() or o.Shape.SubShapes):
            sites.append(o)
    for o in sites:
        o.Proxy.execute(o)
        o.purgeTouched()
    if gd is not None and not was and gd.Modified:
        gd.Modified = False
    return len(sites)
