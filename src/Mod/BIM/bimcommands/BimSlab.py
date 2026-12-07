# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2017 Yorik van Havre
# SPDX-FileNotice: Part of the FreeCAD project.

################################################################################
#                                                                              #
#   FreeCAD is free software: you can redistribute it and/or modify            #
#   it under the terms of the GNU Lesser General Public License as             #
#   published by the Free Software Foundation, either version 2.1              #
#   of the License, or (at your option) any later version.                     #
#                                                                              #
#   FreeCAD is distributed in the hope that it will be useful,                 #
#   but WITHOUT ANY WARRANTY; without even the implied warranty                #
#   of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.                    #
#   See the GNU Lesser General Public License for more details.                #
#                                                                              #
#   You should have received a copy of the GNU Lesser General Public           #
#   License along with FreeCAD. If not, see https://www.gnu.org/licenses       #
#                                                                              #
################################################################################

"""The BIM Slab command"""

import FreeCAD
import FreeCADGui

QT_TRANSLATE_NOOP = FreeCAD.Qt.QT_TRANSLATE_NOOP
translate = FreeCAD.Qt.translate


def _is_solid(obj):
    shape = getattr(obj, "Shape", None)
    return shape is not None and not shape.isNull() and bool(shape.Solids)


def footprint(obj):
    """Outline object under a solid or a list of solids (the outer edge of their lowest horizontal
    faces), for a slab."""
    import Part

    objs = obj if isinstance(obj, (list, tuple)) else [obj]
    obj = objs[0]
    shape = Part.makeCompound([o.Shape for o in objs])
    z = shape.BoundBox.ZMin
    tol = 1e-6
    low = [
        f
        for f in shape.Faces
        if abs(f.BoundBox.ZMin - z) < tol and abs(f.BoundBox.ZMax - z) < tol
    ]
    if not low:
        raise ValueError("no horizontal bottom face under " + ", ".join(o.Label for o in objs))
    merged = low[0].fuse(low[1:]).removeSplitter() if len(low) > 1 else low[0]
    outer = max(merged.Faces, key=lambda f: f.Area).OuterWire
    out = obj.Document.addObject("Part::Feature", "SlabOutline")
    out.Label = (obj.Label if len(objs) == 1 else "Walls") + " footprint"
    out.Shape = Part.Face(outer)
    if FreeCAD.GuiUp:
        out.ViewObject.Visibility = False
    return out


class BIM_Slab:

    def __init__(self):
        self.observing = False

    def GetResources(self):
        return {
            "Pixmap": "BIM_Slab",
            "MenuText": QT_TRANSLATE_NOOP("BIM_Slab", "Slab"),
            "ToolTip": QT_TRANSLATE_NOOP("BIM_Slab", "Creates a slab from a planar shape"),
            "Accel": "S,B",
        }

    def IsActive(self):
        v = hasattr(FreeCADGui.getMainWindow().getActiveWindow(), "getSceneGraph")
        return v

    def Activated(self):
        self.removeObserver()
        sel = FreeCADGui.Selection.getSelection()
        if sel:
            self.proceed()
        else:
            if hasattr(FreeCADGui, "draftToolBar"):
                FreeCADGui.draftToolBar.selectUi(on_close_call=self.finish)
            FreeCAD.Console.PrintMessage(translate("BIM", "Select a planar object") + "\n")
            FreeCADGui.HintManager.show(
                FreeCADGui.InputHint(
                    translate("BIM", "%1 select a planar object"),
                    FreeCADGui.UserInput.MouseLeft,
                )
            )
            FreeCADGui.Selection.addObserver(self)
            self.observing = True

    def addSelection(self, document, obj_name, _sub_name, _position):
        obj = FreeCAD.getDocument(document).getObject(obj_name)
        if obj:
            self.proceed(obj)

    def proceed(self, obj=None):
        self.removeObserver()
        if obj is None:
            sel = FreeCADGui.Selection.getSelection()
            # one object, or several solids (e.g. walls) whose common footprint makes the slab
            objs = sel if len(sel) == 1 or (sel and all(_is_solid(o) for o in sel)) else []
        else:
            objs = [obj]
        if objs:
            FreeCADGui.addModule("Arch")
            FreeCAD.ActiveDocument.openTransaction("Create Slab")
            if _is_solid(objs[0]):
                # walls (or any solids) give their footprint; extruding the solid itself made a wall-tall "slab"
                FreeCADGui.addModule("bimcommands.BimSlab")
                FreeCADGui.doCommand(
                    "base = bimcommands.BimSlab.footprint(["
                    + ", ".join("FreeCAD.ActiveDocument." + o.Name for o in objs)
                    + "])"
                )
            else:
                FreeCADGui.doCommand("base = FreeCAD.ActiveDocument." + objs[0].Name)
            FreeCADGui.doCommand("s = Arch.makeStructure(base, height=200)")
            FreeCADGui.doCommand("s.Label = " + repr(translate("BIM", "Slab")))
            FreeCADGui.doCommand('s.IfcType = "Slab"')
            FreeCADGui.doCommand("s.Normal = FreeCAD.Vector(0,0,-1)")
            FreeCAD.ActiveDocument.commitTransaction()
            FreeCAD.ActiveDocument.recompute()
        self.finish()

    def removeObserver(self):
        if self.observing:
            FreeCADGui.Selection.removeObserver(self)
            self.observing = False

    def finish(self):
        self.removeObserver()
        FreeCADGui.HintManager.hide()
        if hasattr(FreeCADGui, "draftToolBar"):
            FreeCADGui.draftToolBar.offUi()


FreeCADGui.addCommand("BIM_Slab", BIM_Slab())
