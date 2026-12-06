"""What a model holds, in a form two FreeCADs can be compared by. The same text runs in the window (e2e_probe),
in the AI's worker (fcad peek) and in freecadcmd (e2e_reopen.py)."""
CONTAINERS = ("BuildingPart", "_Site")


def snap(doc):
    out = []
    for o in doc.Objects:
        kind = type(getattr(o, "Proxy", None)).__name__
        e = {"label": o.Label, "type": o.TypeId, "kind": kind}
        sh = getattr(o, "Shape", None) if o.TypeId != "App::Link" else None
        # a storey's merged shape is refreshed only on save: its members are compared instead
        if kind not in CONTAINERS and sh is not None and not sh.isNull():
            bb = sh.BoundBox
            e["vol_m3"] = round(sh.Volume / 1e9, 4)
            e["box_mm"] = [int(round(v)) for v in (bb.XMin, bb.YMin, bb.ZMin, bb.XMax, bb.YMax, bb.ZMax)]
        if o.TypeId == "Mesh::Feature":
            e["facets"] = o.Mesh.CountFacets
        if o.TypeId == "App::Link":
            e["link"] = o.LinkedObject.Label if o.LinkedObject is not None else None
            e["at_mm"] = [int(round(v)) for v in o.Placement.Base]
        if hasattr(o, "Group"):
            e["group"] = sorted(x.Label for x in o.Group)
        out.append(e)
    return sorted(out, key=lambda e: (e["label"], e["type"]))
