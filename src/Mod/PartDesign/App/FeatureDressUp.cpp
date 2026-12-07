// SPDX-License-Identifier: LGPL-2.1-or-later

/***************************************************************************
 *   Copyright (c) 2010 Juergen Riegel <FreeCAD@juergen-riegel.net>        *
 *                                                                         *
 *   This file is part of the FreeCAD CAx development system.              *
 *                                                                         *
 *   This library is free software; you can redistribute it and/or         *
 *   modify it under the terms of the GNU Library General Public           *
 *   License as published by the Free Software Foundation; either          *
 *   version 2 of the License, or (at your option) any later version.      *
 *                                                                         *
 *   This library  is distributed in the hope that it will be useful,      *
 *   but WITHOUT ANY WARRANTY; without even the implied warranty of        *
 *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the         *
 *   GNU Library General Public License for more details.                  *
 *                                                                         *
 *   You should have received a copy of the GNU Library General Public     *
 *   License along with this library; see the file COPYING.LIB. If not,    *
 *   write to the Free Software Foundation, Inc., 59 Temple Place,         *
 *   Suite 330, Boston, MA  02111-1307, USA                                *
 *                                                                         *
 ***************************************************************************/

#include <charconv>
#include <map>
#include <unordered_map>
#include <utility>

#include <Bnd_Box.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <BRepBndLib.hxx>
#include <BRepGProp.hxx>
#include <BRep_Builder.hxx>
#include <Geom2d_Curve.hxx>
#include <GProp_GProps.hxx>
#include <BRep_Tool.hxx>
#include <ChFi3d.hxx>
#include <Standard_Failure.hxx>
#include <TopExp.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopTools_IndexedMapOfShape.hxx>
#include <TopTools_IndexedDataMapOfShapeListOfShape.hxx>
#include <TopExp_Explorer.hxx>


#include <boost/algorithm/string/predicate.hpp>

#include "FeatureDressUp.h"
#include <Base/Console.h>
#include <App/Document.h>
#include <Base/Exception.h>
#include "Mod/Part/App/TopoShapeMapper.h"

FC_LOG_LEVEL_INIT("PartDesign", true, true)

using namespace PartDesign;

namespace PartDesign
{


PROPERTY_SOURCE(PartDesign::DressUp, PartDesign::FeatureAddSub)

DressUp::DressUp()
{
    ADD_PROPERTY(Base, (nullptr));
    Placement.setStatus(App::Property::ReadOnly, true);

    ADD_PROPERTY_TYPE(
        SupportTransform,
        (false),
        "Base",
        App::Prop_None,
        "Include the base additive/subtractive shape when used in pattern features.\n"
        "If disabled, only the dressed part of the shape is used for patterning."
    );

    AddSubShape.setStatus(App::Property::Output, true);
    Operation.setStatus(App::Property::Hidden, true);
}

short DressUp::mustExecute() const
{
    if (Base.getValue() && Base.getValue()->isTouched()) {
        return 1;
    }
    return PartDesign::FeatureAddSub::mustExecute();
}

void DressUp::positionByBaseFeature()
{
    Part::Feature* base = static_cast<Part::Feature*>(BaseFeature.getValue());
    if (base && base->isDerivedFrom<Part::Feature>()) {
        this->Placement.setValue(base->Placement.getValue());
    }
}

Part::Feature* DressUp::getBaseObject(bool silent) const
{
    Part::Feature* rv = Feature::getBaseObject(/* silent = */ true);
    if (rv) {
        return rv;
    }

    const char* err = nullptr;
    App::DocumentObject* base = Base.getValue();
    if (base) {
        if (base->isDerivedFrom<Part::Feature>()) {
            rv = static_cast<Part::Feature*>(base);
        }
        else {
            err = "Linked object is not a Part object";
        }
    }
    else {
        err = "No Base object linked";
    }

    if (!silent && err) {
        throw Base::RuntimeError(err);
    }

    return rv;
}

void DressUp::getContinuousEdges(Part::TopoShape TopShape, std::vector<std::string>& SubNames)
{

    std::vector<std::string> FaceNames;

    getContinuousEdges(TopShape, SubNames, FaceNames);
}

void DressUp::getContinuousEdges(
    Part::TopoShape TopShape,
    std::vector<std::string>& SubNames,
    std::vector<std::string>& FaceNames
)
{
    using namespace std::string_view_literals;

    TopTools_IndexedMapOfShape mapOfEdges;
    TopTools_IndexedDataMapOfShapeListOfShape mapEdgeFace;

    TopExp::MapShapesAndAncestors(TopShape.getShape(), TopAbs_EDGE, TopAbs_FACE, mapEdgeFace);
    TopExp::MapShapes(TopShape.getShape(), TopAbs_EDGE, mapOfEdges);

    const auto parseIndex = [](std::string_view value) -> int {
        int index = 0;

        const auto [ptr, ec] = std::from_chars(value.data(), value.data() + value.size(), index);

        if (ec != std::errc {} || ptr != value.data() + value.size()) {
            return 0;
        }

        return index;
    };

    unsigned int i = 0;
    while (i < SubNames.size()) {
        const std::string_view subName {SubNames[i]};

        if (subName.starts_with("Edge"sv)) {
            const int edgeIndex = parseIndex(subName.substr(4));

            if (edgeIndex < 1 || edgeIndex > mapOfEdges.Extent()) {
                SubNames.erase(SubNames.begin() + i);
                continue;
            }

            const TopoDS_Edge edge = TopoDS::Edge(mapOfEdges.FindKey(edgeIndex));

            const TopTools_ListOfShape& faces = mapEdgeFace.FindFromKey(edge);

            if (faces.Extent() != 2) {
                SubNames.erase(SubNames.begin() + i);
                continue;
            }

            const GeomAbs_Shape cont
                = BRep_Tool::Continuity(edge, TopoDS::Face(faces.First()), TopoDS::Face(faces.Last()));

            if (cont != GeomAbs_C0) {
                SubNames.erase(SubNames.begin() + i);
                continue;
            }

            ++i;
        }
        else if (subName.starts_with("Face"sv)) {
            const int faceIndex = parseIndex(subName.substr(4));

            if (faceIndex < 1) {
                SubNames.erase(SubNames.begin() + i);
                continue;
            }

            const TopoDS_Shape face = TopShape.getSubShape(SubNames[i].c_str(), true);

            if (face.IsNull()) {
                SubNames.erase(SubNames.begin() + i);
                continue;
            }

            TopTools_IndexedMapOfShape mapOfFaceEdges;
            TopExp::MapShapes(face, TopAbs_EDGE, mapOfFaceEdges);

            for (int j = 1; j <= mapOfFaceEdges.Extent(); ++j) {
                const int edgeIndex = mapOfEdges.FindIndex(mapOfFaceEdges.FindKey(j));

                if (edgeIndex <= 0) {
                    continue;
                }

                const std::string edgeName = "Edge" + std::to_string(edgeIndex);

                if (std::ranges::find(SubNames, edgeName) == SubNames.end()) {
                    SubNames.push_back(edgeName);
                }
            }

            FaceNames.emplace_back(subName);
            SubNames.erase(SubNames.begin() + i);
        }
        else if (subName.starts_with("Solid"sv)) {
            const int solidIndex = parseIndex(subName.substr(5));

            if (solidIndex < 1) {
                SubNames.erase(SubNames.begin() + i);
                continue;
            }

            const TopoDS_Shape solid = TopShape.getSubShape(SubNames[i].c_str(), true);

            if (solid.IsNull()) {
                SubNames.erase(SubNames.begin() + i);
                continue;
            }

            TopTools_IndexedMapOfShape mapOfSolidEdges;
            TopExp::MapShapes(solid, TopAbs_EDGE, mapOfSolidEdges);

            for (int j = 1; j <= mapOfSolidEdges.Extent(); ++j) {
                const int edgeIndex = mapOfEdges.FindIndex(mapOfSolidEdges.FindKey(j));

                if (edgeIndex <= 0) {
                    continue;
                }

                const std::string edgeName = "Edge" + std::to_string(edgeIndex);

                if (std::ranges::find(SubNames, edgeName) == SubNames.end()) {
                    SubNames.push_back(edgeName);
                }
            }

            SubNames.erase(SubNames.begin() + i);
        }
        else {
            SubNames.erase(SubNames.begin() + i);
        }
    }
}

void DressUp::dressSolidsSeparately(
    TopoShape& result,
    const TopoShape& base,
    const std::vector<TopoShape>& edges,
    const SolidDressUp& dressUp
)
{
    std::vector<TopoShape> parts;
    std::size_t dressed = 0;
    for (const auto& solid : base.getSubTopoShapes(TopAbs_SOLID)) {
        std::vector<TopoShape> own;
        for (const auto& edge : edges) {
            if (solid.findShape(edge.getShape())) {
                own.push_back(edge);
            }
        }
        if (own.empty()) {
            parts.push_back(solid);
            continue;
        }
        dressed += own.size();
        TopoShape part(0, result.Hasher);
        dressUp(part, solid, own);
        parts.push_back(part);
    }
    if (dressed != edges.size()) {
        FC_THROWM(Base::CADKernelError, "edge does not belong to a solid of the shape");
    }
    result.makeElementCompound(parts);
}

bool DressUp::leavesBase(const TopoShape& base, const TopoShape& result)
{
    if (base.isNull() || result.isNull()) {
        return false;
    }
    GProp_GProps props;
    BRepGProp::VolumeProperties(result.getShape(), props);
    if (props.Mass() <= 0.0) {
        return true;
    }
    // a blend stays inside the convex hull of its base; the cheap box is enough when it fits
    Bnd_Box baseBox;
    BRepBndLib::Add(base.getShape(), baseBox, false);
    const double slack = 1e-3 + 1e-6 * sqrt(baseBox.SquareExtent());
    const auto exceeds = [slack](const Bnd_Box& box, const Bnd_Box& limit) {
        const gp_Pnt lower = limit.CornerMin();
        const gp_Pnt upper = limit.CornerMax();
        const gp_Pnt min = box.CornerMin();
        const gp_Pnt max = box.CornerMax();
        return min.X() < lower.X() - slack || min.Y() < lower.Y() - slack
            || min.Z() < lower.Z() - slack || max.X() > upper.X() + slack
            || max.Y() > upper.Y() + slack || max.Z() > upper.Z() + slack;
    };
    Bnd_Box resultBox;
    BRepBndLib::Add(result.getShape(), resultBox, false);
    if (!exceeds(resultBox, baseBox)) {
        return false;
    }
    Bnd_Box exactBase;
    Bnd_Box exactResult;
    BRepBndLib::AddOptimal(base.getShape(), exactBase, false, false);
    BRepBndLib::AddOptimal(result.getShape(), exactResult, false, false);
    return exceeds(exactResult, exactBase);
}

namespace
{
// True when the two faces touch along the edge (a cusp or a smooth joint): neither convex nor concave
bool facesTouchAlongEdge(const TopoDS_Edge& edge, const TopoDS_Face& first, const TopoDS_Face& second)
{
    gp_Vec normals[2];
    const TopoDS_Face faces[2] = {first, second};
    for (int i = 0; i < 2; ++i) {
        double start = 0.0;
        double end = 0.0;
        Handle(Geom2d_Curve) curve = BRep_Tool::CurveOnSurface(edge, faces[i], start, end);
        if (curve.IsNull()) {
            return true;
        }
        const gp_Pnt2d uv = curve->Value((start + end) / 2);
        gp_Pnt point;
        gp_Vec du;
        gp_Vec dv;
        BRepAdaptor_Surface(faces[i]).D1(uv.X(), uv.Y(), point, du, dv);
        normals[i] = du.Crossed(dv);
        if (normals[i].Magnitude() < gp::Resolution()) {
            return true;
        }
    }
    return normals[0].IsParallel(normals[1], 1e-3);
}
}  // namespace

bool DressUp::changesVolumeTheWrongWay(
    const TopoShape& base,
    const TopoShape& result,
    const std::vector<TopoShape>& edges
)
{
    if (base.isNull() || result.isNull() || edges.empty()) {
        return false;
    }
    TopTools_IndexedDataMapOfShapeListOfShape edgeFaces;
    TopExp::MapShapesAndAncestors(base.getShape(), TopAbs_EDGE, TopAbs_FACE, edgeFaces);
    bool convex = false;
    bool concave = false;
    for (const auto& edge : edges) {
        if (!edgeFaces.Contains(edge.getShape())) {
            return false;
        }
        const TopTools_ListOfShape& faces = edgeFaces.FindFromKey(edge.getShape());
        if (faces.Extent() != 2) {
            return false;
        }
        if (facesTouchAlongEdge(
                TopoDS::Edge(edge.getShape()),
                TopoDS::Face(faces.First()),
                TopoDS::Face(faces.Last())
            )) {
            return false;
        }
        const auto type = ChFi3d::DefineConnectType(
            TopoDS::Edge(edge.getShape()),
            TopoDS::Face(faces.First()),
            TopoDS::Face(faces.Last()),
            1e-4,
            Standard_True
        );
        if (type == ChFiDS_Convex) {
            convex = true;
        }
        else if (type == ChFiDS_Concave) {
            concave = true;
        }
        else {
            return false;
        }
    }
    if (convex == concave) {
        return false;
    }
    GProp_GProps before;
    GProp_GProps after;
    BRepGProp::VolumeProperties(base.getShape(), before);
    BRepGProp::VolumeProperties(result.getShape(), after);
    const double slack = 1e-6 * std::abs(before.Mass());
    return convex ? after.Mass() > before.Mass() + slack : after.Mass() < before.Mass() - slack;
}

bool DressUp::dressEdgeGroupsSeparately(
    TopoShape& result,
    const TopoShape& base,
    const std::vector<TopoShape>& edges,
    const SolidDressUp& dressUp
)
{
    // edges that share a vertex belong to one group
    std::vector<std::size_t> group(edges.size());
    std::unordered_map<TopoDS_Shape, std::size_t, Part::ShapeHasher, Part::ShapeHasher> owner;
    const auto root = [&group](std::size_t i) {
        while (group[i] != i) {
            i = group[i] = group[group[i]];
        }
        return i;
    };
    for (std::size_t i = 0; i < edges.size(); ++i) {
        group[i] = i;
        for (TopExp_Explorer xp(edges[i].getShape(), TopAbs_VERTEX); xp.More(); xp.Next()) {
            auto found = owner.emplace(xp.Current(), i);
            if (!found.second) {
                group[root(i)] = root(found.first->second);
            }
        }
    }
    std::map<std::size_t, std::vector<TopoShape>> groups;
    for (std::size_t i = 0; i < edges.size(); ++i) {
        groups[root(i)].push_back(edges[i]);
    }
    if (groups.size() < 2) {
        return false;
    }
    try {
        TopoShape current = base;
        bool first = true;
        for (const auto& [id, members] : groups) {
            std::vector<TopoShape> own;
            for (const auto& edge : members) {
                // the earlier steps rebuilt the solid: find the same edge again by geometry
                auto same = first ? std::vector<TopoShape> {edge}
                                  : current.findSubShapesWithSharedVertex(edge);
                if (same.size() != 1) {
                    return false;
                }
                own.push_back(same.front());
            }
            TopoShape step(0, result.Hasher);
            dressUp(step, current, own);
            if (step.isNull()) {
                return false;
            }
            current = step;
            first = false;
        }
        result = current;
        return true;
    }
    catch (const Standard_Failure&) {
        return false;
    }
    catch (const Base::Exception&) {
        return false;
    }
}

std::string DressUp::referenceOwnerLabel() const
{
    auto* owner = Base.getValue();
    return owner ? owner->Label.getValue() : std::string("the base feature");
}

std::vector<TopoShape> DressUp::getContinuousEdges(const TopoShape& shape)
{
    std::vector<TopoShape> ret;
    std::unordered_set<TopoDS_Shape, Part::ShapeHasher, Part::ShapeHasher> shapeSet;

    auto addEdge = [&](const TopoDS_Shape& subshape, const std::string& ref) {
        if (!shapeSet.insert(subshape).second) {
            return;
        }

        const auto faces = shape.findAncestorsShapes(subshape, TopAbs_FACE);

        if (faces.size() != 2) {
            FC_WARN(getFullName() << ": skip edge " << ref << " with less two attaching faces");
            return;
        }

        const TopoDS_Shape& face1 = faces.front();
        const TopoDS_Shape& face2 = faces.back();

        const GeomAbs_Shape cont
            = BRep_Tool::Continuity(TopoDS::Edge(subshape), TopoDS::Face(face1), TopoDS::Face(face2));

        if (cont != GeomAbs_C0) {
            FC_WARN(getFullName() << ": skip edge " << ref << " that is not C0 continuous");
            return;
        }

        ret.push_back(subshape);
    };

    for (const auto& v : Base.getShadowSubs()) {
        const auto& ref = v.newName.size() ? v.newName : v.oldName;

        const TopoDS_Shape subshape = shape.getSubShape(ref.c_str(), true);

        if (subshape.IsNull()) {
            FC_THROWM(
                Base::CADKernelError,
                "reference " << ref << " not found in " << referenceOwnerLabel()
            );
        }

        switch (subshape.ShapeType()) {
            case TopAbs_EDGE:
                addEdge(subshape, ref);
                break;

            case TopAbs_FACE:
            case TopAbs_WIRE:
            case TopAbs_SOLID:
                for (TopExp_Explorer exp(subshape, TopAbs_EDGE); exp.More(); exp.Next()) {
                    addEdge(exp.Current(), ref);
                }
                break;

            default:
                FC_WARN(
                    getFullName() << ": skip invalid shape '" << ref << "' with type "
                                  << TopoShape::shapeName(subshape.ShapeType())
                );
                break;
        }
    }

    return ret;
}

std::vector<TopoShape> DressUp::getFaces(const TopoShape& shape)
{
    std::vector<TopoShape> ret;
    const auto& vals = Base.getSubValues();
    const auto& subs = Base.getShadowSubs();
    for (size_t i = 0; i < vals.size(); ++i) {
        const std::string& val = vals[i];
        if (!boost::starts_with(val, "Face")) {
            continue;
        }
        // The shadow subs run parallel to all sub values, not only to the faces
        const std::string& ref = (i < subs.size() && subs[i].newName.size()) ? subs[i].newName : val;
        TopoShape subshape;
        try {
            subshape = shape.getSubTopoShape(ref.c_str());
        }
        catch (...) {
        }

        if (subshape.isNull()) {
            FC_ERR(getFullName() << ": invalid face reference '" << ref << "'");
            throw Part::NullShapeException(
                "reference " + ref + " not found in " + referenceOwnerLabel()
            );
        }

        if (subshape.shapeType() != TopAbs_FACE) {
            FC_WARN(
                getFullName() << ": skip invalid shape '" << ref << "' with type "
                              << subshape.shapeName()
            );
            continue;
        }
        ret.push_back(subshape);
    }
    return ret;
}

void DressUp::onChanged(const App::Property* prop)
{
    if (prop == &Base) {
        if (BaseFeature.getValue() && Base.getValue() != BaseFeature.getValue()) {
            BaseFeature.setValue(Base.getValue());
        }
    }
    else if (prop == &Shape || prop == &SupportTransform) {
        if (!getDocument()->testStatus(App::Document::Restoring)
            && !getDocument()->isPerformingTransaction()) {
            // AddSubShape acts as a shape cache; invalidate so Transformed
            // can rebuild it lazily via getAddSubShape().
            AddSubShape.setValue(Part::TopoShape());
        }
    }

    Feature::onChanged(prop);
}

void DressUp::onBaseFeatureRerouted(
    App::DocumentObject* oldBase,
    App::DocumentObject* newBase,
    BaseFeatureChange change
)
{
    if (change == BaseFeatureChange::Removal && relinkToMatchingSubelements(Base, oldBase, newBase)) {
        return;
    }
    if (newBase && Base.getValue() && Base.getValue() != newBase) {
        // The inserted feature may not have a shape yet. Preserve the element references
        // so they can be resolved against its shape after recompute.
        auto subs = Base.getSubValues(false);
        auto shadows = Base.getShadowSubs();
        Base.setValue(newBase, std::move(subs), std::move(shadows));
        if (auto* newFeature = freecad_cast<Part::Feature*>(newBase);
            newFeature && !newFeature->Shape.getShape().isNull()) {
            Base.updateElementReference(newBase, false, true);
        }
    }
}

void DressUp::getAddSubShape(Part::TopoShape& addShape, Part::TopoShape& subShape)
{
    Part::TopoShape res = AddSubShape.getShape();

    if (res.isNull()) {
        try {
            std::vector<Part::TopoShape> shapes;
            Part::TopoShape shape = Shape.getShape();
            shape.setPlacement(Base::Placement());

            FeatureAddSub* base = nullptr;
            if (SupportTransform.getValue()) {
                // SupportTransform means transform the support together with
                // the dressing. So we need to find the previous support
                // feature (which must be of type FeatureAddSub), and skipping
                // any consecutive DressUp in-between.
                for (Feature* current = this;; current = static_cast<DressUp*>(base)) {
                    base = freecad_cast<FeatureAddSub*>(current->getBaseObject(true));
                    if (!base) {
                        FC_THROWM(
                            Base::CADKernelError,
                            "Cannot find additive or subtractive support for " << getFullName()
                        );
                    }
                    if (!base->isDerivedFrom<DressUp>()) {
                        break;
                    }
                }
            }

            Part::TopoShape baseShape;
            if (base) {
                baseShape = base->getBaseTopoShape(true);
                baseShape.move(base->getLocation().Inverted());
                if (base->getAddSubType() == Type::Additive) {
                    if (!baseShape.isNull() && baseShape.hasSubShape(TopAbs_SOLID)) {
                        shapes.emplace_back(shape.makeElementCut(baseShape.getShape()));
                    }
                    else {
                        shapes.push_back(shape);
                    }
                }
                else {
                    BRep_Builder builder;
                    TopoDS_Compound comp;
                    builder.MakeCompound(comp);
                    // push an empty compound to indicate null additive shape
                    shapes.emplace_back(comp);
                    if (!baseShape.isNull() && baseShape.hasSubShape(TopAbs_SOLID)) {
                        shapes.emplace_back(baseShape.makeElementCut(shape.getShape()));
                    }
                    else {
                        shapes.push_back(shape);
                    }
                }
            }
            else {
                baseShape = getBaseTopoShape();
                baseShape.move(getLocation().Inverted());
                shapes.emplace_back(shape.makeElementCut(baseShape.getShape()));
                shapes.emplace_back(baseShape.makeElementCut(shape.getShape()));
            }

            // Make a compound to contain both additive and subtractive shape,
            // bceause a dressing (e.g. a fillet) can either be additive or
            // subtractive. And the dressup feature can contain mixture of both.
            AddSubShape.setValue(Part::TopoShape().makeElementCompound(shapes));
        }
        catch (Standard_Failure& e) {
            FC_THROWM(
                Base::CADKernelError,
                "Failed to calculate AddSub shape: " << e.GetMessageString()
            );
        }
        res = AddSubShape.getShape();
    }

    if (res.isNull()) {
        throw Part::NullShapeException("Null AddSub shape");
    }

    if (res.getShape().ShapeType() != TopAbs_COMPOUND) {
        addShape = res;
    }
    else {
        int count = res.countSubShapes(TopAbs_SHAPE);
        if (!count) {
            throw Part::NullShapeException("Null AddSub shape");
        }
        if (count) {
            Part::TopoShape s = res.getSubTopoShape(TopAbs_SHAPE, 1);
            if (!s.isNull() && s.hasSubShape(TopAbs_SOLID)) {
                addShape = s;
            }
        }
        if (count > 1) {
            Part::TopoShape s = res.getSubTopoShape(TopAbs_SHAPE, 2);
            if (!s.isNull() && s.hasSubShape(TopAbs_SOLID)) {
                subShape = s;
            }
        }
    }
}

void DressUp::updatePreviewShape()
{
    auto shape = Shape.getShape();
    auto baseFeature = freecad_cast<Feature*>(BaseFeature.getValue());

    if (!baseFeature || baseFeature->Shape.getShape().isNull()) {
        PreviewShape.setValue(Shape.getShape());
        return;
    }

    std::vector<int> faces, edges, vertices;
    getGeneratedShapes(faces, edges, vertices);

    if (faces.empty()) {
        PreviewShape.setValue(TopoDS_Shape());
        return;
    }

    shape.setPlacement(Base::Placement());

    BRep_Builder builder;
    TopoDS_Compound comp;
    builder.MakeCompound(comp);

    for (int faceId : faces) {
        builder.Add(comp, shape.getSubShape(TopAbs_FACE, faceId));
    }

    Part::TopoShape preview(comp);
    preview.mapSubElement(shape);

    PreviewShape.setValue(preview);
}

}  // namespace PartDesign
