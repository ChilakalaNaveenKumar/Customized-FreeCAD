// SPDX-License-Identifier: LGPL-2.1-or-later

/***************************************************************************
 *   Copyright (c) 2015 Stefan Tröger <stefantroeger@gmx.net>              *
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

#include <algorithm>
#include <cmath>
#include <map>
#include <string>
#include <vector>

#include <BRepAdaptor_Surface.hxx>
#include <BRepAlgoAPI_Defeaturing.hxx>
#include <BRepGProp.hxx>
#include <BRepOffset_Mode.hxx>
#include <GProp_GProps.hxx>
#include <gp_Cylinder.hxx>
#include <Standard_Failure.hxx>
#include <Precision.hxx>
#include <ShapeUpgrade_RemoveLocations.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>


#include <Base/Exception.h>
#include <Mod/Part/App/TopoShapeOpCode.h>
#include "FeatureThickness.h"

FC_LOG_LEVEL_INIT("PartDesign", true, true)

using namespace PartDesign;

namespace
{
void ensureValidWall(const Part::TopoShape& wall, const char* message)
{
    if (wall.isNull() || !wall.isValid() || wall.countSubShapes(TopAbs_SOLID) != 1) {
        throw Base::CADKernelError(message);
    }
}

/** Build a wall centered on the retained shell of a solid.
 *
 * The closing faces are removed by the ordinary skin-thickness operation.
 * Two exact one-sided walls are built at half the requested thickness in
 * each direction and regular-fused across their shared source shell.
 */
Part::TopoShape makeRectoVersoThickness(
    const Part::TopoShape& solid,
    const std::vector<Part::TopoShape>& closingFaces,
    double thickness,
    double tolerance,
    bool intersection,
    Part::JoinType join,
    long tag
)
{
    const double distance = std::abs(thickness) / 2.0;
    if (distance <= tolerance) {
        throw Base::CADKernelError("Recto-verso half-thickness must exceed the modeling tolerance");
    }

    // Signed offsets are only meaningful for consistently oriented solids.
    // Imported and programmatically constructed solids are not guaranteed to
    // have that orientation, so normalize it without resetting element names.
    Part::TopoShape orientedSolid = solid;
    orientedSolid.fixSolidOrientation();

    constexpr auto skinMode = static_cast<short>(BRepOffset_Skin);
    Part::TopoShape recto = orientedSolid.makeElementThickSolid(
        closingFaces,
        distance,
        tolerance,
        intersection,
        false,
        skinMode,
        join,
        "RectoVersoRecto"
    );
    Part::TopoShape verso = orientedSolid.makeElementThickSolid(
        closingFaces,
        -distance,
        tolerance,
        intersection,
        false,
        skinMode,
        join,
        "RectoVersoVerso"
    );
    ensureValidWall(recto, "Recto-verso positive-side wall is invalid");
    ensureValidWall(verso, "Recto-verso negative-side wall is invalid");

    Part::TopoShape result(tag);
    result.makeElementFuse({recto, verso}, "RectoVerso", tolerance);
    if (result.isNull() || !result.isValid() || result.countSubShapes(TopAbs_SOLID) != 1) {
        throw Base::CADKernelError("Recto-verso thickness produced an invalid solid");
    }
    return result;
}

// True if the offset left the volume of the solid unchanged, i.e. no wall was made
bool isUnhollowed(const Part::TopoShape& solid, const Part::TopoShape& result)
{
    if (result.isNull()) {
        return true;
    }
    GProp_GProps before;
    GProp_GProps after;
    BRepGProp::VolumeProperties(solid.getShape(), before);
    BRepGProp::VolumeProperties(result.getShape(), after);
    const double volume = std::abs(before.Mass());
    return std::abs(std::abs(after.Mass()) - volume) <= 1e-9 * volume;
}

// True for a cylindrical round (material on the axis side) no larger than the wall
bool isSmallRound(const TopoDS_Face& face, double wall)
{
    BRepAdaptor_Surface surface(face);
    if (surface.GetType() != GeomAbs_Cylinder || surface.Cylinder().Radius() > wall) {
        return false;
    }
    gp_Pnt point;
    gp_Vec du;
    gp_Vec dv;
    surface.D1(
        (surface.FirstUParameter() + surface.LastUParameter()) / 2,
        (surface.FirstVParameter() + surface.LastVParameter()) / 2,
        point,
        du,
        dv
    );
    gp_Vec outward = du.Crossed(dv);
    if (face.Orientation() == TopAbs_REVERSED) {
        outward.Reverse();
    }
    const gp_Ax1 axis = surface.Cylinder().Axis();
    gp_Vec radial(axis.Location(), point);
    radial -= radial.Dot(gp_Vec(axis.Direction())) * gp_Vec(axis.Direction());
    return outward.Dot(radial) > 0.0;
}

// OCC cannot offset a round inwards by more than its radius. Inside, such a corner is sharp,
// so the hollow is taken from the solid without these rounds. Null if that does not work.
Part::TopoShape inwardWallWithoutSmallRounds(
    const Part::TopoShape& solid,
    const std::vector<Part::TopoShape>& openings,
    double distance,
    double tolerance,
    bool intersection,
    Part::JoinType join
)
{
    try {
        BRepAlgoAPI_Defeaturing defeature;
        defeature.SetShape(solid.getShape());
        bool found = false;
        for (TopExp_Explorer xp(solid.getShape(), TopAbs_FACE); xp.More(); xp.Next()) {
            const bool isOpening = std::ranges::any_of(openings, [&xp](const auto& opening) {
                return opening.getShape().IsSame(xp.Current());
            });
            if (!isOpening
                && isSmallRound(TopoDS::Face(xp.Current()), std::abs(distance) + tolerance)) {
                defeature.AddFaceToRemove(xp.Current());
                found = true;
            }
        }
        if (!found) {
            return {};
        }
        defeature.Build();
        if (!defeature.IsDone() || defeature.HasErrors()) {
            return {};
        }
        Part::TopoShape plain(0, solid.Hasher);
        plain.makeElementShape(defeature, solid, Part::OpCodes::Defeaturing);
        std::vector<Part::TopoShape> plainOpenings;
        for (const auto& opening : openings) {
            const TopTools_ListOfShape& modified = defeature.Modified(opening.getShape());
            if (modified.IsEmpty()) {
                plainOpenings.push_back(opening);
            }
            for (const auto& face : modified) {
                plainOpenings.emplace_back(face);
            }
        }
        constexpr auto skinMode = static_cast<short>(BRepOffset_Skin);
        const Part::TopoShape wall = plain.makeElementThickSolid(
            plainOpenings,
            distance,
            tolerance,
            intersection,
            false,
            skinMode,
            join
        );
        if (wall.isNull() || !wall.isValid() || isUnhollowed(plain, wall)) {
            return {};
        }
        Part::TopoShape result = solid.makeElementCut(plain.makeElementCut(wall));
        if (result.isNull() || !result.isValid() || result.countSubShapes(TopAbs_SOLID) != 1) {
            return {};
        }
        return result;
    }
    catch (const Standard_Failure&) {
        return {};
    }
    catch (const Base::Exception&) {
        return {};
    }
}
}  // namespace

const char* PartDesign::Thickness::ModeEnums[] = {"Skin", "Pipe", "RectoVerso", nullptr};
const char* PartDesign::Thickness::JoinEnums[] = {"Arc", "Intersection", nullptr};

PROPERTY_SOURCE(PartDesign::Thickness, PartDesign::DressUp)

Thickness::Thickness()
{
    ADD_PROPERTY_TYPE(Value, (1.0), "Thickness", App::Prop_None, "Thickness value");
    ADD_PROPERTY_TYPE(Mode, (0L), "Thickness", App::Prop_None, "Mode");
    Mode.setEnums(ModeEnums);
    ADD_PROPERTY_TYPE(Join, (0L), "Thickness", App::Prop_None, "Join type");
    Join.setEnums(JoinEnums);
    ADD_PROPERTY_TYPE(
        Reversed,
        (true),
        "Thickness",
        App::Prop_None,
        "Apply the thickness towards the solids interior"
    );
    ADD_PROPERTY_TYPE(Intersection, (false), "Thickness", App::Prop_None, "Enable intersection-handling");
}

int16_t Thickness::mustExecute() const
{
    if (Placement.isTouched() || Value.isTouched() || Mode.isTouched() || Join.isTouched()
        || Reversed.isTouched() || Intersection.isTouched()) {
        return 1;
    }
    return DressUp::mustExecute();
}

App::DocumentObjectExecReturn* Thickness::execute()
{
    if (onlyHaveRefined()) {
        return App::DocumentObject::StdReturn;
    }

    // Base shape
    Part::TopoShape TopShape;
    try {
        TopShape = getBaseTopoShape();
    }
    catch (Base::Exception& e) {
        return new App::DocumentObjectExecReturn(e.what());
    }

    // Set transform to identity so occ will perform this operation
    // in local coordinates
    TopShape.setTransform(Base::Matrix4D());
    if (auto* base = getBaseObject(/* silent = */ true)) {
        Placement.setValue(base->Placement.getValue());
    }

    const std::vector<std::string>& subStrings = Base.getSubValues(true);

    // If the base has no sub elements listed just return a copy of the base.
    if (subStrings.empty()) {
        this->Shape.setValue(TopShape);
        return App::DocumentObject::StdReturn;
    }

    // OCC cannot offset a sphere whose pole carries a location
    ShapeUpgrade_RemoveLocations removeLocations;
    removeLocations.Remove(TopShape.getShape());
    TopShape.setShape(removeLocations.GetResult(), false);

    std::map<int, std::vector<TopoShape>> closeFaces;
    for (const auto& it : subStrings) {
        TopoDS_Shape face;
        try {
            face = TopShape.getSubShape(it.c_str());
        }
        catch (...) {
        }
        if (face.IsNull()) {
            return new App::DocumentObjectExecReturn(
                QT_TRANSLATE_NOOP("Exception", "Invalid face reference")
            );
        }
        // We found the sub element (face) so let's get its history index in our shape
        int index = TopShape.findAncestor(face, TopAbs_SOLID);
        if (!index) {
            FC_WARN(getFullName() << ": Ignore non-solid face  " << it);
            continue;
        }
        closeFaces[index].emplace_back(face);
    }

    bool reversed = Reversed.getValue();
    bool intersection = Intersection.getValue();
    double thickness = (reversed ? -1. : 1.) * Value.getValue();
    double tol = Precision::Confusion();
    auto mode = static_cast<int16_t>(Mode.getValue());
    auto join = Join.getValue();

    std::vector<TopoShape> shapes;
    auto count = static_cast<int>(TopShape.countSubShapes(TopAbs_SOLID));
    if (!count) {
        return new App::DocumentObjectExecReturn("No solid");
    }
    // we do not offer tangent join type
    if (join == 1) {
        join = 2;
    }

    if (fabs(thickness) > 2 * tol) {
        for (auto loopIndex = 1; loopIndex <= count; ++loopIndex) {
            std::vector<TopoShape> dummy;
            const auto* faces = &dummy;
            TopoShape solid = count > 1 ? TopShape.getSubTopoShape(TopAbs_SOLID, loopIndex)
                                        : TopShape;
            if (auto found = closeFaces.find(loopIndex); found != closeFaces.end()) {
                faces = &found->second;
                solid = TopShape.getSubTopoShape(TopAbs_SOLID, loopIndex);
            }
            else if (count > 1) {
                // no opening was selected on this solid, so it is left as it is
                shapes.push_back(solid);
                continue;
            }
            TopoShape res(0);
            try {
                const auto joinType = static_cast<Part::JoinType>(join);
                if (mode == BRepOffset_RectoVerso) {
                    res = makeRectoVersoThickness(
                        solid,
                        *faces,
                        thickness,
                        tol,
                        intersection,
                        joinType,
                        getID()
                    );
                }
                else {
                    std::string failure;
                    try {
                        res = solid.makeElementThickSolid(
                            *faces,
                            thickness,
                            tol,
                            intersection,
                            false,
                            mode,
                            joinType
                        );
                    }
                    catch (const Standard_Failure& e) {
                        failure = e.GetMessageString();
                        res = TopoShape(0);
                    }
                    const bool failed = res.isNull() || !res.isValid()
                        || (!faces->empty() && isUnhollowed(solid, res));
                    if (failed && mode == BRepOffset_Skin && thickness < 0) {
                        const TopoShape retry = inwardWallWithoutSmallRounds(
                            solid,
                            *faces,
                            thickness,
                            tol,
                            intersection,
                            joinType
                        );
                        if (!retry.isNull()) {
                            res = retry;
                            failure.clear();
                        }
                    }
                    if (!failure.empty()) {
                        throw Standard_Failure(failure.c_str());
                    }
                    // OCC can hand back the untouched solid instead of a wall (GH-33974)
                    if (mode == BRepOffset_Skin && !faces->empty() && isUnhollowed(solid, res)) {
                        return new App::DocumentObjectExecReturn(
                            QT_TRANSLATE_NOOP("Exception", "Thickness produced an invalid shape")
                        );
                    }
                }
                shapes.push_back(res);
            }
            catch (Standard_Failure& e) {
                FC_ERR("Exception on making thick solid: " << e.GetMessageString());
                return new App::DocumentObjectExecReturn("Failed to make thick solid");
            }
        }
    }

    TopoShape result(0);
    if (shapes.size() > 1) {
        result.makeElementFuse(shapes);
    }
    else if (shapes.empty()) {
        result = TopShape;
    }
    else {
        result = shapes.front();
    }
    if (!shapes.empty() && !result.isValid()) {
        return new App::DocumentObjectExecReturn(
            QT_TRANSLATE_NOOP("Exception", "Thickness produced an invalid shape")
        );
    }

    // store shape before refinement
    this->rawShape = result;
    result = refineShapeIfActive(result);
    this->Shape.setValue(getSolid(result));
    return App::DocumentObject::StdReturn;
}
