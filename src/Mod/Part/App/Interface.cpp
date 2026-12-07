// SPDX-License-Identifier: LGPL-2.1-or-later

/***************************************************************************
 *   Copyright (c) 2022 Werner Mayer <wmayer[at]users.sourceforge.net>     *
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

#include <BRepAdaptor_Surface.hxx>
#include <BRepTools_Modifier.hxx>
#include <GeomAbs_SurfaceType.hxx>
#include <Interface_Static.hxx>
#include <ShapeCustom_ConvertToBSpline.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Vertex.hxx>
#include <gp_Lin.hxx>
#include <BRep_Tool.hxx>
#include <Precision.hxx>


#include "Interface.h"


using namespace Part;

TopoDS_Shape Interface::prepareForStepWrite(const TopoDS_Shape& shape)
{
    if (shape.IsNull()) {
        return shape;
    }
    // A revolved face with a vertex on its axis (a sphere-like patch) reads back as its
    // complement from STEP; revolution faces written as B-spline surfaces read back right.
    bool needed = false;
    for (TopExp_Explorer ex(shape, TopAbs_FACE); ex.More() && !needed; ex.Next()) {
        BRepAdaptor_Surface surface(TopoDS::Face(ex.Current()));
        if (surface.GetType() != GeomAbs_SurfaceOfRevolution) {
            continue;
        }
        gp_Lin axis(surface.AxeOfRevolution());
        for (TopExp_Explorer vx(ex.Current(), TopAbs_VERTEX); vx.More(); vx.Next()) {
            if (axis.Distance(BRep_Tool::Pnt(TopoDS::Vertex(vx.Current()))) < Precision::Confusion()) {
                needed = true;
                break;
            }
        }
    }
    if (!needed) {
        return shape;
    }
    Handle(ShapeCustom_ConvertToBSpline) convert = new ShapeCustom_ConvertToBSpline;
    convert->SetExtrusionMode(Standard_False);
    convert->SetRevolutionMode(Standard_True);
    convert->SetOffsetMode(Standard_False);
    convert->SetPlaneMode(Standard_False);
    BRepTools_Modifier modifier(shape, convert);
    return modifier.IsDone() ? modifier.ModifiedShape(shape) : shape;
}

/* Further parameters from
 * https://dev.opencascade.org/doc/overview/html/occt_user_guides__step.html and
 * https://dev.opencascade.org/doc/overview/html/occt_user_guides__iges.html
 */

/* Common:
 * read.precision.mode
 * read.precision.val
 * read.maxprecision.mode
 * read.maxprecision.val
 * read.stdsameparameter.mode
 * read.surfacecurve.mode
 * read.encoderegularity.angle
 * xstep.cascade.unit
 *
 * write.precision.mode
 * write.precision.val
 * write.surfacecurve.mode
 */

/* Undocumented
 * read.stepcaf.subshapes.name
 * write.stepcaf.subshapes.name
 * write.convertsurface.mode
 * write.step.nonmanifold
 * read.iges.onlyvisible
 * write.iges.offset.mode
 * write.iges.plane.mode
 */

/* STEP specific:
 * step.angleunit.mode
 * read.step.resource.name
 * read.step.sequence
 * read.step.product.mode
 * read.step.product.context
 * read.step.shape.repr
 * read.step.assembly.level
 * read.step.shape.relationship
 * read.step.shape.aspect
 * read.step.constructivegeom.relationship
 * read.step.tessellated
 *
 * write.step.resource.name
 * write.step.sequence
 * write.step.vertex.mode
 * write.step.tessellated
 */

/* IGES specific:
 * read.iges.bspline.continuity
 * read.iges.bspline.approxd1.mode
 * read.iges.resource.name
 * read.iges.sequence
 *
 * write.iges.header.receiver
 * write.iges.resource.name
 * write.iges.sequence
 */

void Interface::writeStepAssembly(Interface::Assembly mode)
{
    Interface_Static::SetIVal("write.step.assembly", static_cast<int>(mode));
}

Standard_CString Interface::writeStepScheme()
{
    return Interface_Static::CVal("write.step.schema");
}

bool Interface::writeStepScheme(Standard_CString scheme)
{
    return Interface_Static::SetCVal("write.step.schema", scheme);
}

bool Interface::writeStepUnit(Standard_CString unit)
{
    return Interface_Static::SetCVal("write.step.unit", unit);
}

bool Interface::writeStepUnit(Interface::Unit unit)
{
    switch (unit) {
        case Interface::Unit::Meter:
            return Interface_Static::SetCVal("write.step.unit", "M");
        case Interface::Unit::Inch:
            return Interface_Static::SetCVal("write.step.unit", "INCH");
        default:
            return Interface_Static::SetCVal("write.step.unit", "MM");
    }
}

Standard_CString Interface::writeStepUnit()
{
    return Interface_Static::CVal("write.step.unit");
}

Standard_CString Interface::writeStepHeaderProduct()
{
    return Interface_Static::CVal("write.step.product.name");
}

bool Interface::writeStepHeaderProduct(Standard_CString name)
{
    return Interface_Static::SetCVal("write.step.product.name", name);
}

Standard_CString Interface::writeIgesHeaderAuthor()
{
    return Interface_Static::CVal("write.iges.header.author");
}

bool Interface::writeIgesHeaderAuthor(Standard_CString name)
{
    return Interface_Static::SetCVal("write.iges.header.author", name);
}

Standard_CString Interface::writeIgesHeaderCompany()
{
    return Interface_Static::CVal("write.iges.header.company");
}

bool Interface::writeIgesHeaderCompany(Standard_CString name)
{
    return Interface_Static::SetCVal("write.iges.header.company", name);
}

Standard_CString Interface::writeIgesHeaderProduct()
{
    return Interface_Static::CVal("write.iges.header.product");
}

bool Interface::writeIgesHeaderProduct(Standard_CString name)
{
    return Interface_Static::SetCVal("write.iges.header.product", name);
}

bool Interface::writeIgesUnit(Standard_CString unit)
{
    return Interface_Static::SetCVal("write.iges.unit", unit);
}

bool Interface::writeIgesUnit(Interface::Unit unit)
{
    switch (unit) {
        case Unit::Meter:
            return Interface_Static::SetCVal("write.iges.unit", "M");
        case Unit::Inch:
            return Interface_Static::SetCVal("write.iges.unit", "INCH");
        default:
            return Interface_Static::SetCVal("write.iges.unit", "MM");
    }
}

Standard_CString Interface::writeIgesUnit()
{
    return Interface_Static::CVal("write.iges.unit");
}

int Interface::writeIgesBrepMode()
{
    return Interface_Static::IVal("write.iges.brep.mode");
}

bool Interface::writeIgesBrepMode(int mode)
{
    return Interface_Static::SetIVal("write.iges.brep.mode", mode);
}
