// SPDX-License-Identifier: LGPL-2.1-or-later

/***************************************************************************
 *   Copyright (c) 2023 Werner Mayer <wmayer[at]users.sourceforge.net>     *
 *                                                                         *
 *   This file is part of FreeCAD.                                         *
 *                                                                         *
 *   FreeCAD is free software: you can redistribute it and/or modify it    *
 *   under the terms of the GNU Lesser General Public License as           *
 *   published by the Free Software Foundation, either version 2.1 of the  *
 *   License, or (at your option) any later version.                       *
 *                                                                         *
 *   FreeCAD is distributed in the hope that it will be useful, but        *
 *   WITHOUT ANY WARRANTY; without even the implied warranty of            *
 *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU      *
 *   Lesser General Public License for more details.                       *
 *                                                                         *
 *   You should have received a copy of the GNU Lesser General Public      *
 *   License along with FreeCAD. If not, see                               *
 *   <https://www.gnu.org/licenses/>.                                      *
 *                                                                         *
 **************************************************************************/


#include <cmath>
#include <cstdio>
#include <map>
#include <set>
#include <string>
#include <vector>

#include <boost/core/ignore_unused.hpp>
#include <Standard_Version.hxx>
#include <BRep_Builder.hxx>
#include <BRepBuilderAPI_Transform.hxx>
#include <TDataStd_Name.hxx>
#include <TDataStd_TreeNode.hxx>
#include <TDF_Tool.hxx>
#include <XCAFDoc.hxx>
#include <XCAFDoc_Location.hxx>
#include <Message_ProgressRange.hxx>
#include <Quantity_ColorRGBA.hxx>
#include <RWGltf_CafReader.hxx>
#include <TDF_Label.hxx>
#include <TDF_TagSource.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XCAFDoc_ColorTool.hxx>
#include <XCAFDoc_ShapeTool.hxx>
#include <XCAFDoc_VisMaterial.hxx>
#include <XCAFDoc_VisMaterialTool.hxx>

#include "ReaderGltf.h"
#include "Tools.h"
#include <Base/Exception.h>
#include <Mod/Part/App/TopoShape.h>
#include <Mod/Part/App/Tools.h>

using namespace Import;

// NOLINTNEXTLINE
ReaderGltf::ReaderGltf(const Base::FileInfo& file)
    : file {file}
{}

// NOLINTNEXTLINE
void ReaderGltf::read(Handle(TDocStd_Document) hDoc, const Message_ProgressRange& theProgress)
{
    const double unit = 0.001;  // mm
    RWGltf_CafReader aReader;
    aReader.SetSystemLengthUnit(unit);
    aReader.SetSystemCoordinateSystem(RWMesh_CoordinateSystem_Zup);
    aReader.SetDocument(hDoc);
    aReader.SetParallel(true);

    TCollection_AsciiString filename(file.filePath().c_str());
    Standard_Boolean ret = aReader.Perform(filename, theProgress);
    if (!ret) {
        throw Base::FileException("Cannot read from file: ", file);
    }

    processDocument(hDoc);
    bakeScales(hDoc);
}

namespace
{
// Moves the scale of glTF nodes out of the instance locations (a Placement cannot hold it) and
// into the geometry: a prototype used at several scales gets one scaled copy per scale.
class ScaleBaker
{
public:
    explicit ScaleBaker(const Handle(TDocStd_Document) & hDoc)
        : shapeTool {XCAFDoc_DocumentTool::ShapeTool(hDoc->Main())}
        , colorTool {XCAFDoc_DocumentTool::ColorTool(hDoc->Main())}
    {}

    void run()
    {
        TDF_LabelSequence all;
        shapeTool->GetShapes(all);
        TDF_LabelSequence roots;
        shapeTool->GetFreeShapes(roots);
        bool scaled = false;
        for (Standard_Integer i = 1; i <= all.Length(); i++) {
            TDF_LabelSequence components;
            XCAFDoc_ShapeTool::GetComponents(all.Value(i), components);
            auto& uses = original[key(all.Value(i))];
            for (Standard_Integer j = 1; j <= components.Length(); j++) {
                uses.push_back(use(components.Value(j)));
                scaled = scaled || !isOne(uses.back().location.ScaleFactor());
            }
        }
        std::vector<Use> rootUses;
        std::set<std::string> keep;
        for (Standard_Integer i = 1; i <= roots.Length(); i++) {
            keep.insert(key(roots.Value(i)));
            if (XCAFDoc_ShapeTool::IsReference(roots.Value(i))) {
                // a scene root with its own transform is a located instance of its prototype
                rootUses.push_back(use(roots.Value(i)));
                scaled = scaled || !isOne(rootUses.back().location.ScaleFactor());
            }
            else {
                rootUses.push_back(Use {TDF_Label(), roots.Value(i), gp_Trsf()});
            }
        }
        if (!scaled) {
            return;
        }

        for (const Use& root : rootUses) {
            place(root, 1.0);
        }

        // prototypes that are no longer used would otherwise be imported as extra objects
        for (bool removed = true; removed;) {
            removed = false;
            TDF_LabelSequence nowFree;
            shapeTool->GetFreeShapes(nowFree);
            for (Standard_Integer i = 1; i <= nowFree.Length(); i++) {
                if (keep.count(key(nowFree.Value(i))) == 0) {
                    removed = shapeTool->RemoveShape(nowFree.Value(i)) || removed;
                }
            }
        }
        shapeTool->UpdateAssemblies();
    }

private:
    struct Use
    {
        TDF_Label component;
        TDF_Label prototype;
        gp_Trsf location;
    };

    static Use use(const TDF_Label& instance)
    {
        Use result;
        result.component = instance;
        result.location = XCAFDoc_ShapeTool::GetLocation(instance).Transformation();
        XCAFDoc_ShapeTool::GetReferredShape(instance, result.prototype);
        return result;
    }

    // Rewrites one instance in place, its parent being scaled by `parentScale`.
    void place(const Use& instance, double parentScale)
    {
        const double inner = parentScale * instance.location.ScaleFactor();
        const TDF_Label prototype = atScale(instance.prototype, inner);
        if (instance.component.IsNull()) {
            return;
        }
        XCAFDoc_Location::Set(instance.component, unscaled(instance.location, parentScale));
        if (prototype != instance.prototype) {
            refer(instance.component, prototype);
        }
    }

    static bool isOne(double scale)
    {
        return std::fabs(scale - 1.0) < 1e-9;
    }

    static std::string key(const TDF_Label& label)
    {
        TCollection_AsciiString entry;
        TDF_Tool::Entry(label, entry);
        return entry.ToCString();
    }

    static TopLoc_Location unscaled(gp_Trsf trsf, double parentScale)
    {
        trsf.SetScaleFactor(1.0);
        trsf.SetTranslationPart(gp_Vec(trsf.TranslationPart()) * parentScale);
        return {trsf};
    }

    void copyAttributes(const TDF_Label& from, const TDF_Label& to) const
    {
        Handle(TDataStd_Name) name;
        if (from.FindAttribute(TDataStd_Name::GetID(), name)) {
            TDataStd_Name::Set(to, name->Get());
        }
        for (auto type : {XCAFDoc_ColorGen, XCAFDoc_ColorSurf, XCAFDoc_ColorCurv}) {
            Quantity_ColorRGBA color;
            if (colorTool->GetColor(from, type, color)) {
                colorTool->SetColor(to, color, type);
            }
        }
    }

    // The label that stands for `prototype` with everything inside it scaled by `scale`.
    TDF_Label atScale(const TDF_Label& prototype, double scale)
    {
        char rounded[32];
        std::snprintf(rounded, sizeof(rounded), "@%.9g", scale);
        const std::string id = key(prototype) + rounded;
        auto known = done.find(id);
        if (known != done.end()) {
            return known->second;
        }

        const std::vector<Use>& uses = original[key(prototype)];
        TDF_Label result = prototype;
        if (uses.empty()) {
            if (!isOne(scale)) {
                result = scaledShape(prototype, scale);
            }
            done[id] = result;
            return result;
        }

        if (isOne(scale)) {
            // in place: only the location and the referred prototype of each instance change
            done[id] = result;
            for (const Use& instance : uses) {
                place(instance, 1.0);
            }
            return result;
        }

        result = shapeTool->NewShape();
        done[id] = result;
        copyAttributes(prototype, result);
        for (const Use& use : uses) {
            const TDF_Label inner = atScale(use.prototype, scale * use.location.ScaleFactor());
            const TDF_Label component
                = shapeTool->AddComponent(result, inner, unscaled(use.location, scale));
            copyAttributes(use.component, component);
        }
        return result;
    }

    TDF_Label scaledShape(const TDF_Label& prototype, double scale) const
    {
        gp_Trsf trsf;
        trsf.SetScaleFactor(scale);
        BRepBuilderAPI_Transform transform(shapeTool->GetShape(prototype), trsf, Standard_True);
        const TDF_Label copy = shapeTool->AddShape(transform.Shape(), Standard_False, Standard_False);
        copyAttributes(prototype, copy);

        TDF_LabelSequence subShapes;
        XCAFDoc_ShapeTool::GetSubShapes(prototype, subShapes);
        for (Standard_Integer i = 1; i <= subShapes.Length(); i++) {
            const TopoDS_Shape part = transform.ModifiedShape(shapeTool->GetShape(subShapes.Value(i)));
            TDF_Label partLabel;
            if (!part.IsNull() && shapeTool->AddSubShape(copy, part, partLabel)) {
                copyAttributes(subShapes.Value(i), partLabel);
            }
        }
        return copy;
    }

    static void refer(const TDF_Label& component, const TDF_Label& prototype)
    {
        Handle(TDataStd_TreeNode) reference;
        if (component.FindAttribute(XCAFDoc::ShapeRefGUID(), reference)) {
            reference->Remove();
            TDataStd_TreeNode::Set(prototype, XCAFDoc::ShapeRefGUID())->Append(reference);
        }
    }

    Handle(XCAFDoc_ShapeTool) shapeTool;
    Handle(XCAFDoc_ColorTool) colorTool;
    std::map<std::string, std::vector<Use>> original;
    std::map<std::string, TDF_Label> done;
};
}  // namespace

// NOLINTNEXTLINE
void ReaderGltf::bakeScales(Handle(TDocStd_Document) hDoc)
{
    ScaleBaker(hDoc).run();
}

// NOLINTNEXTLINE
void ReaderGltf::processDocument(Handle(TDocStd_Document) hDoc)
{
    Handle(XCAFDoc_ShapeTool) aShapeTool = XCAFDoc_DocumentTool::ShapeTool(hDoc->Main());

    TDF_LabelSequence shapeLabels;
    aShapeTool->GetShapes(shapeLabels);
    for (Standard_Integer i = 1; i <= shapeLabels.Length(); i++) {
        auto topLevelshape = shapeLabels.Value(i);
        TopoDS_Shape shape = aShapeTool->GetShape(topLevelshape);
        if (!shape.IsNull()) {
            TDF_LabelSequence subShapeLabels;
            if (XCAFDoc_ShapeTool::GetSubShapes(topLevelshape, subShapeLabels)) {
                TopoDS_Shape compound = processSubShapes(hDoc, subShapeLabels);
                aShapeTool->SetShape(topLevelshape, compound);
            }
            else {
                aShapeTool->SetShape(topLevelshape, fixShape(shape));
            }
        }
    }
}

// NOLINTNEXTLINE
TopoDS_Shape ReaderGltf::processSubShapes(
    Handle(TDocStd_Document) hDoc,
    const TDF_LabelSequence& subShapeLabels
)
{
    TopoDS_Compound compound;
    Handle(XCAFDoc_ShapeTool) aShapeTool = XCAFDoc_DocumentTool::ShapeTool(hDoc->Main());
    Handle(XCAFDoc_ColorTool) aColorTool = XCAFDoc_DocumentTool::ColorTool(hDoc->Main());
    Handle(XCAFDoc_VisMaterialTool) aVisTool = XCAFDoc_DocumentTool::VisMaterialTool(hDoc->Main());

    BRep_Builder builder;
    builder.MakeCompound(compound);
    for (Standard_Integer i = 1; i <= subShapeLabels.Length(); i++) {
        auto faceLabel = subShapeLabels.Value(i);

        // OCCT handles colors of a glTF with material labels but the ImportOCAF(2) class
        // expects color labels. Thus, the material labels are converted into color labels.
        Handle(XCAFDoc_VisMaterial) aVisMat = aVisTool->GetShapeMaterial(faceLabel);

        Quantity_ColorRGBA rgba;
        bool hasVisMat {false};
        if (!aVisMat.IsNull()) {
            rgba = aVisMat->BaseColor();
            hasVisMat = true;
        }

        TopoDS_Shape face = aShapeTool->GetShape(faceLabel);
        TopoDS_Shape fixed = fixShape(face);
        builder.Add(compound, fixed);
        aShapeTool->SetShape(faceLabel, fixed);

        if (hasVisMat) {
            aColorTool->SetColor(faceLabel, rgba, XCAFDoc_ColorSurf);
        }
    }

    return {std::move(compound)};
}

bool ReaderGltf::cleanup() const
{
    return clean;
}

void ReaderGltf::setCleanup(bool value)
{
    clean = value;
}

TopoDS_Shape ReaderGltf::fixShape(TopoDS_Shape shape)  // NOLINT
{
    // The glTF reader creates a compound of faces that only contains the triangulation
    // but not the underlying surfaces. This leads to faces without boundaries.
    // The triangulation is used to create a valid shape.
    const double tolerance = 0.5;
    std::vector<Base::Vector3d> points;
    std::vector<Data::ComplexGeoData::Facet> facets;
    Part::TopoShape sh(shape);
    sh.getFaces(points, facets, tolerance);
    sh.setFaces(points, facets, tolerance);

    if (cleanup()) {
        sh.sewShape();
        try {
            return sh.removeSplitter();
        }
        catch (const Standard_Failure& e) {
            return sh.getShape();
        }
    }

    return sh.getShape();
}
