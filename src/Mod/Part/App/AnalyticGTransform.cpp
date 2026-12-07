// SPDX-License-Identifier: LGPL-2.1-or-later

/***************************************************************************
 *   Copyright (c) 2026 FreeCAD contributors                               *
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

#include <cmath>
#include <unordered_map>

#include <BRepCheck_Analyzer.hxx>
#include <BRepTools.hxx>
#include <BRepTools_Modification.hxx>
#include <BRepTools_Modifier.hxx>
#include <BRep_Tool.hxx>
#include <Geom2dConvert.hxx>
#include <Geom2d_BSplineCurve.hxx>
#include <Geom2d_BezierCurve.hxx>
#include <Geom2d_Line.hxx>
#include <Geom2d_TrimmedCurve.hxx>
#include <GeomAPI.hxx>
#include <Geom_BSplineCurve.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Geom_BezierCurve.hxx>
#include <Geom_BezierSurface.hxx>
#include <Geom_Circle.hxx>
#include <Geom_CylindricalSurface.hxx>
#include <Geom_Ellipse.hxx>
#include <Geom_Line.hxx>
#include <Geom_Plane.hxx>
#include <Geom_RectangularTrimmedSurface.hxx>
#include <Geom_SurfaceOfLinearExtrusion.hxx>
#include <Geom_TrimmedCurve.hxx>
#include <Precision.hxx>
#include <Standard_Failure.hxx>
#include <TColStd_Array1OfInteger.hxx>
#include <TColStd_Array1OfReal.hxx>
#include <TColgp_Array1OfPnt2d.hxx>
#include <TopExp_Explorer.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Vertex.hxx>
#include <gp_Pln.hxx>

#include "AnalyticGTransform.h"

namespace
{

Handle(Geom_Curve) basisOf(Handle(Geom_Curve) curve)
{
    while (!curve.IsNull() && curve->IsKind(STANDARD_TYPE(Geom_TrimmedCurve))) {
        curve = Handle(Geom_TrimmedCurve)::DownCast(curve)->BasisCurve();
    }
    return curve;
}

Handle(Geom_Surface) basisOf(Handle(Geom_Surface) surface)
{
    while (!surface.IsNull() && surface->IsKind(STANDARD_TYPE(Geom_RectangularTrimmedSurface))) {
        surface = Handle(Geom_RectangularTrimmedSurface)::DownCast(surface)->BasisSurface();
    }
    return surface;
}

Handle(Geom2d_Curve) basisOf(Handle(Geom2d_Curve) curve)
{
    while (!curve.IsNull() && curve->IsKind(STANDARD_TYPE(Geom2d_TrimmedCurve))) {
        curve = Handle(Geom2d_TrimmedCurve)::DownCast(curve)->BasisCurve();
    }
    return curve;
}

bool hasAnalyticImage(const Handle(Geom_Curve) & source)
{
    Handle(Geom_Curve) curve = basisOf(source);
    return !curve.IsNull()
        && (curve->IsKind(STANDARD_TYPE(Geom_Line)) || curve->IsKind(STANDARD_TYPE(Geom_Circle))
            || curve->IsKind(STANDARD_TYPE(Geom_Ellipse))
            || curve->IsKind(STANDARD_TYPE(Geom_BSplineCurve))
            || curve->IsKind(STANDARD_TYPE(Geom_BezierCurve)));
}

bool hasAnalyticImage(const Handle(Geom_Surface) & source)
{
    Handle(Geom_Surface) surface = basisOf(source);
    if (surface.IsNull()) {
        return false;
    }
    if (surface->IsKind(STANDARD_TYPE(Geom_SurfaceOfLinearExtrusion))) {
        return hasAnalyticImage(Handle(Geom_SurfaceOfLinearExtrusion)::DownCast(surface)->BasisCurve());
    }
    return surface->IsKind(STANDARD_TYPE(Geom_Plane))
        || surface->IsKind(STANDARD_TYPE(Geom_CylindricalSurface))
        || surface->IsKind(STANDARD_TYPE(Geom_BSplineSurface))
        || surface->IsKind(STANDARD_TYPE(Geom_BezierSurface));
}

// Parameters of the image: t' = factor * t + shift
struct CurveImage
{
    Handle(Geom_Curve) curve;
    double factor = 1.0;
    double shift = 0.0;
};

// Parameters of the image: u' = uu * u + uv * v + u0, v' = vv * v
struct SurfaceImage
{
    Handle(Geom_Surface) surface;
    double uu = 1.0;
    double uv = 0.0;
    double u0 = 0.0;
    double vv = 1.0;

    gp_XY point(const gp_XY& uvPoint) const
    {
        return {uu * uvPoint.X() + uv * uvPoint.Y() + u0, vv * uvPoint.Y()};
    }
    gp_XY vector(const gp_XY& uvVector) const
    {
        return {uu * uvVector.X() + uv * uvVector.Y(), vv * uvVector.Y()};
    }
    bool isIdentity() const
    {
        return uu == 1.0 && uv == 0.0 && u0 == 0.0 && vv == 1.0;
    }
};

class AnalyticGTrsfModification: public BRepTools_Modification
{
public:
    explicit AnalyticGTrsfModification(const gp_GTrsf& trsf)
        : trsf(trsf)
        , linear(trsf.VectorialPart())
    {
        // upper bound of the stretch, used for the tolerances like OCCT's own modification
        double square = 0.0;
        for (int col = 1; col <= 3; ++col) {
            square = std::max(square, linear.Column(col).SquareModulus());
        }
        const bool orthogonal = std::abs(linear.Column(1).Dot(linear.Column(2)))
                + std::abs(linear.Column(1).Dot(linear.Column(3)))
                + std::abs(linear.Column(2).Dot(linear.Column(3)))
            <= Precision::Confusion() * square;
        stretch = std::max(1.0, std::sqrt(orthogonal ? square : 3.0 * square));
    }

    bool failed() const
    {
        return hasFailed;
    }

    bool supports(const TopoDS_Shape& shape) const
    {
        if (std::abs(linear.Determinant()) <= gp::Resolution()) {
            return false;
        }
        for (TopExp_Explorer faces(shape, TopAbs_FACE); faces.More(); faces.Next()) {
            const TopoDS_Face& face = TopoDS::Face(faces.Current());
            Handle(Geom_Surface) surface = basisOf(BRep_Tool::Surface(face));
            if (!hasAnalyticImage(surface)) {
                return false;
            }
            if (surface->IsKind(STANDARD_TYPE(Geom_Plane))) {
                continue;
            }
            for (TopExp_Explorer edges(face, TopAbs_EDGE); edges.More(); edges.Next()) {
                double first {};
                double last {};
                Handle(Geom2d_Curve) pcurve = basisOf(
                    BRep_Tool::CurveOnSurface(TopoDS::Edge(edges.Current()), face, first, last)
                );
                if (pcurve.IsNull()
                    || !(
                        pcurve->IsKind(STANDARD_TYPE(Geom2d_Line))
                        || pcurve->IsKind(STANDARD_TYPE(Geom2d_BSplineCurve))
                        || pcurve->IsKind(STANDARD_TYPE(Geom2d_BezierCurve))
                    )) {
                    return false;
                }
            }
        }
        for (TopExp_Explorer edges(shape, TopAbs_EDGE); edges.More(); edges.Next()) {
            const TopoDS_Edge& edge = TopoDS::Edge(edges.Current());
            double first {};
            double last {};
            Handle(Geom_Curve) curve = BRep_Tool::Curve(edge, first, last);
            if (curve.IsNull() ? !BRep_Tool::Degenerated(edge) : !hasAnalyticImage(curve)) {
                return false;
            }
        }
        return true;
    }

    bool NewSurface(
        const TopoDS_Face& face,
        Handle(Geom_Surface) & surface,
        TopLoc_Location& location,
        double& tolerance,
        bool& reverseWires,
        bool& reverseFace
    ) override
    {
        surface = imageOf(face).surface;
        location.Identity();
        tolerance = BRep_Tool::Tolerance(face) * stretch;
        reverseWires = false;
        reverseFace = trsf.IsNegative();
        return check(!surface.IsNull());
    }

    bool NewCurve(
        const TopoDS_Edge& edge,
        Handle(Geom_Curve) & curve,
        TopLoc_Location& location,
        double& tolerance
    ) override
    {
        double first {};
        double last {};
        if (BRep_Tool::Curve(edge, first, last).IsNull()) {
            return false;
        }
        curve = imageOf(edge).curve;
        location.Identity();
        tolerance = BRep_Tool::Tolerance(edge) * stretch;
        return check(!curve.IsNull());
    }

    bool NewPoint(const TopoDS_Vertex& vertex, gp_Pnt& point, double& tolerance) override
    {
        point = imageOf(BRep_Tool::Pnt(vertex));
        tolerance = BRep_Tool::Tolerance(vertex) * stretch;
        return true;
    }

    bool NewCurve2d(
        const TopoDS_Edge& edge,
        const TopoDS_Face& face,
        const TopoDS_Edge& /*newEdge*/,
        const TopoDS_Face& /*newFace*/,
        Handle(Geom2d_Curve) & pcurve,
        double& tolerance
    ) override
    {
        tolerance = BRep_Tool::Tolerance(edge) * stretch;
        try {
            pcurve = imageOfPCurve(edge, face);
        }
        catch (const Standard_Failure&) {
            pcurve.Nullify();
        }
        return check(!pcurve.IsNull());
    }

    bool NewParameter(
        const TopoDS_Vertex& vertex,
        const TopoDS_Edge& edge,
        double& parameter,
        double& tolerance
    ) override
    {
        const CurveImage& image = imageOf(edge);
        parameter = image.factor * BRep_Tool::Parameter(vertex, edge) + image.shift;
        tolerance = BRep_Tool::Tolerance(vertex) * stretch;
        return true;
    }

    GeomAbs_Shape Continuity(
        const TopoDS_Edge& edge,
        const TopoDS_Face& face1,
        const TopoDS_Face& face2,
        const TopoDS_Edge& /*newEdge*/,
        const TopoDS_Face& /*newFace1*/,
        const TopoDS_Face& /*newFace2*/
    ) override
    {
        return BRep_Tool::Continuity(edge, face1, face2);
    }

    DEFINE_STANDARD_RTTI_INLINE(AnalyticGTrsfModification, BRepTools_Modification)

private:
    bool check(bool ok)
    {
        hasFailed = hasFailed || !ok;
        return ok;
    }

    gp_XYZ imageOf(const gp_XYZ& vector) const
    {
        return vector.Multiplied(linear);
    }

    gp_Pnt imageOf(const gp_Pnt& point) const
    {
        gp_XYZ coord = point.XYZ();
        trsf.Transforms(coord);
        return gp_Pnt(coord);
    }

    // center + a*cos(u) + b*sin(u) as a circle or an ellipse; its parameter is u + shift
    Handle(
        Geom_Curve
    ) makeConic(const gp_Pnt& center, const gp_XYZ& a, const gp_XYZ& b, double& shift) const
    {
        const double angle = 0.5 * std::atan2(2.0 * a.Dot(b), a.SquareModulus() - b.SquareModulus());
        const gp_XYZ major = a * std::cos(angle) + b * std::sin(angle);
        const gp_XYZ minor = b * std::cos(angle) - a * std::sin(angle);
        const double majorRadius = major.Modulus();
        const double minorRadius = minor.Modulus();
        if (minorRadius <= Precision::Confusion()) {
            return {};
        }
        if (majorRadius - minorRadius <= 1e-12 * majorRadius) {
            shift = 0.0;
            return new Geom_Circle(gp_Ax2(center, gp_Dir(a.Crossed(b)), gp_Dir(a)), a.Modulus());
        }
        shift = -angle;
        return new Geom_Ellipse(
            gp_Ax2(center, gp_Dir(major.Crossed(minor)), gp_Dir(major)),
            majorRadius,
            minorRadius
        );
    }

    CurveImage imageOf(const Handle(Geom_Curve) & source) const
    {
        CurveImage image;
        Handle(Geom_Curve) curve = basisOf(source);
        if (auto line = Handle(Geom_Line)::DownCast(curve)) {
            const gp_XYZ direction = imageOf(line->Lin().Direction().XYZ());
            image.factor = direction.Modulus();
            if (image.factor > gp::Resolution()) {
                image.curve = new Geom_Line(imageOf(line->Lin().Location()), gp_Dir(direction));
            }
        }
        else if (auto circle = Handle(Geom_Circle)::DownCast(curve)) {
            const gp_Ax2& pos = circle->Position();
            image.curve = makeConic(
                imageOf(pos.Location()),
                imageOf(pos.XDirection().XYZ() * circle->Radius()),
                imageOf(pos.YDirection().XYZ() * circle->Radius()),
                image.shift
            );
        }
        else if (auto ellipse = Handle(Geom_Ellipse)::DownCast(curve)) {
            const gp_Ax2& pos = ellipse->Position();
            image.curve = makeConic(
                imageOf(pos.Location()),
                imageOf(pos.XDirection().XYZ() * ellipse->MajorRadius()),
                imageOf(pos.YDirection().XYZ() * ellipse->MinorRadius()),
                image.shift
            );
        }
        else if (auto bspline = Handle(Geom_BSplineCurve)::DownCast(curve)) {
            auto copy = Handle(Geom_BSplineCurve)::DownCast(bspline->Copy());
            for (int i = 1; i <= copy->NbPoles(); ++i) {
                copy->SetPole(i, imageOf(copy->Pole(i)));
            }
            image.curve = copy;
        }
        else if (auto bezier = Handle(Geom_BezierCurve)::DownCast(curve)) {
            auto copy = Handle(Geom_BezierCurve)::DownCast(bezier->Copy());
            for (int i = 1; i <= copy->NbPoles(); ++i) {
                copy->SetPole(i, imageOf(copy->Pole(i)));
            }
            image.curve = copy;
        }
        return image;
    }

    SurfaceImage imageOf(const Handle(Geom_Surface) & source) const
    {
        SurfaceImage image;
        Handle(Geom_Surface) surface = basisOf(source);
        if (auto plane = Handle(Geom_Plane)::DownCast(surface)) {
            const gp_Ax3& pos = plane->Position();
            const gp_XYZ x = imageOf(pos.XDirection().XYZ());
            const gp_XYZ y = imageOf(pos.YDirection().XYZ());
            image.uu = x.Modulus();
            const gp_XYZ xDir = x / image.uu;
            image.uv = y.Dot(xDir);
            const gp_XYZ yRest = y - xDir * image.uv;
            image.vv = yRest.Modulus();
            image.surface = new Geom_Plane(
                gp_Ax3(imageOf(pos.Location()), gp_Dir(xDir.Crossed(yRest)), gp_Dir(xDir))
            );
        }
        else if (auto cylinder = Handle(Geom_CylindricalSurface)::DownCast(surface)) {
            const gp_Ax3& pos = cylinder->Position();
            const gp_XYZ a = imageOf(pos.XDirection().XYZ() * cylinder->Radius());
            const gp_XYZ b = imageOf(pos.YDirection().XYZ() * cylinder->Radius());
            const gp_XYZ axis = imageOf(pos.Direction().XYZ());
            Handle(Geom_Curve) section = makeConic(imageOf(pos.Location()), a, b, image.u0);
            if (section.IsNull()) {
                return image;
            }
            image.vv = axis.Modulus();
            auto circle = Handle(Geom_Circle)::DownCast(section);
            if (!circle.IsNull() && gp_Dir(axis).IsParallel(circle->Axis().Direction(), 1e-12)) {
                gp_Ax3 ax3(circle->Location(), gp_Dir(axis), circle->Position().XDirection());
                if (ax3.YDirection().Dot(circle->Position().YDirection()) < 0.0) {
                    ax3.YReverse();
                }
                image.surface = new Geom_CylindricalSurface(ax3, circle->Radius());
            }
            else {
                image.surface = new Geom_SurfaceOfLinearExtrusion(section, gp_Dir(axis));
            }
        }
        else if (auto extrusion = Handle(Geom_SurfaceOfLinearExtrusion)::DownCast(surface)) {
            const CurveImage basis = imageOf(extrusion->BasisCurve());
            if (basis.curve.IsNull()) {
                return image;
            }
            const gp_XYZ direction = imageOf(extrusion->Direction().XYZ());
            image.uu = basis.factor;
            image.u0 = basis.shift;
            image.vv = direction.Modulus();
            image.surface = new Geom_SurfaceOfLinearExtrusion(basis.curve, gp_Dir(direction));
        }
        else if (auto bspline = Handle(Geom_BSplineSurface)::DownCast(surface)) {
            auto copy = Handle(Geom_BSplineSurface)::DownCast(bspline->Copy());
            for (int i = 1; i <= copy->NbUPoles(); ++i) {
                for (int j = 1; j <= copy->NbVPoles(); ++j) {
                    copy->SetPole(i, j, imageOf(copy->Pole(i, j)));
                }
            }
            image.surface = copy;
        }
        else if (auto bezier = Handle(Geom_BezierSurface)::DownCast(surface)) {
            auto copy = Handle(Geom_BezierSurface)::DownCast(bezier->Copy());
            for (int i = 1; i <= copy->NbUPoles(); ++i) {
                for (int j = 1; j <= copy->NbVPoles(); ++j) {
                    copy->SetPole(i, j, imageOf(copy->Pole(i, j)));
                }
            }
            image.surface = copy;
        }
        return image;
    }

    // OCCT's booleans expect the range of a periodic curve or surface to start in [0, 2*pi)
    static double firstPeriodOffset(double start, double shift)
    {
        if (shift == 0.0) {
            return 0.0;
        }
        return 2.0 * M_PI * std::ceil((-start - Precision::PConfusion()) / (2.0 * M_PI));
    }

    const CurveImage& imageOf(const TopoDS_Edge& edge)
    {
        auto it = curves.find(edge);
        if (it == curves.end()) {
            double first {};
            double last {};
            Handle(Geom_Curve) curve = BRep_Tool::Curve(edge, first, last);
            CurveImage image = curve.IsNull() ? CurveImage() : imageOf(curve);
            image.shift += firstPeriodOffset(first + image.shift, image.shift);
            it = curves.emplace(edge, image).first;
        }
        return it->second;
    }

    const SurfaceImage& imageOf(const TopoDS_Face& face)
    {
        auto it = surfaces.find(face);
        if (it == surfaces.end()) {
            SurfaceImage image = imageOf(BRep_Tool::Surface(face));
            if (image.u0 != 0.0) {
                double uMin {};
                double uMax {};
                double vMin {};
                double vMax {};
                BRepTools::UVBounds(face, uMin, uMax, vMin, vMax);
                image.u0 += firstPeriodOffset(image.uu * uMin + image.u0, image.u0);
            }
            it = surfaces.emplace(face, image).first;
        }
        return it->second;
    }

    Handle(Geom2d_Curve) imageOfPCurve(const TopoDS_Edge& edge, const TopoDS_Face& face)
    {
        const SurfaceImage& onFace = imageOf(face);
        const CurveImage& onEdge = imageOf(edge);
        if (onFace.surface.IsNull()) {
            return {};
        }
        if (auto plane = Handle(Geom_Plane)::DownCast(onFace.surface)) {
            return onEdge.curve.IsNull() ? Handle(Geom2d_Curve)()
                                         : GeomAPI::To2d(onEdge.curve, plane->Pln());
        }

        double first {};
        double last {};
        Handle(Geom2d_Curve) source = BRep_Tool::CurveOnSurface(edge, face, first, last);
        if (source.IsNull()) {
            return {};
        }
        const bool sameParameter = onEdge.factor == 1.0 && onEdge.shift == 0.0;
        if (onFace.isIdentity() && sameParameter) {
            return Handle(Geom2d_Curve)::DownCast(source->Copy());
        }
        Handle(Geom2d_Curve) pcurve = basisOf(source);
        if (auto line = Handle(Geom2d_Line)::DownCast(pcurve)) {
            // old point = location + t * direction with t = (t' - shift) / factor
            const gp_XY direction = onFace.vector(line->Direction().XY()) / onEdge.factor;
            const gp_XY origin = onFace.point(line->Location().XY()) - direction * onEdge.shift;
            if (std::abs(direction.Modulus() - 1.0) <= 1e-12) {
                return new Geom2d_Line(gp_Pnt2d(origin), gp_Dir2d(direction));
            }
            const double start = onEdge.factor * first + onEdge.shift;
            const double end = onEdge.factor * last + onEdge.shift;
            TColgp_Array1OfPnt2d poles(1, 2);
            poles(1) = gp_Pnt2d(origin + direction * start);
            poles(2) = gp_Pnt2d(origin + direction * end);
            TColStd_Array1OfReal knots(1, 2);
            knots(1) = start;
            knots(2) = end;
            TColStd_Array1OfInteger mults(1, 2);
            mults.Init(2);
            return new Geom2d_BSplineCurve(poles, knots, mults, 1);
        }

        Handle(Geom2d_BSplineCurve) bspline;
        if (pcurve->IsKind(STANDARD_TYPE(Geom2d_BSplineCurve))) {
            bspline = Handle(Geom2d_BSplineCurve)::DownCast(pcurve->Copy());
        }
        else if (pcurve->IsKind(STANDARD_TYPE(Geom2d_BezierCurve))) {
            bspline = Geom2dConvert::CurveToBSplineCurve(pcurve);
        }
        if (bspline.IsNull()) {
            return {};
        }
        for (int i = 1; i <= bspline->NbPoles(); ++i) {
            bspline->SetPole(i, gp_Pnt2d(onFace.point(bspline->Pole(i).XY())));
        }
        if (!sameParameter) {
            TColStd_Array1OfReal knots(1, bspline->NbKnots());
            for (int i = 1; i <= bspline->NbKnots(); ++i) {
                knots(i) = onEdge.factor * bspline->Knot(i) + onEdge.shift;
            }
            bspline->SetKnots(knots);
        }
        return bspline;
    }

    gp_GTrsf trsf;
    gp_Mat linear;
    double stretch = 1.0;
    bool hasFailed = false;
    std::unordered_map<TopoDS_Shape, CurveImage, TopTools_ShapeMapHasher, TopTools_ShapeMapHasher> curves;
    std::unordered_map<TopoDS_Shape, SurfaceImage, TopTools_ShapeMapHasher, TopTools_ShapeMapHasher> surfaces;
};

}  // namespace

TopoDS_Shape Part::makeAnalyticGTransform(const TopoDS_Shape& shape, const gp_GTrsf& trsf)
{
    if (shape.IsNull()) {
        return {};
    }
    try {
        Handle(AnalyticGTrsfModification) modification = new AnalyticGTrsfModification(trsf);
        if (!modification->supports(shape)) {
            return {};
        }
        BRepTools_Modifier modifier(shape);
        modifier.Perform(modification);
        if (!modifier.IsDone() || modification->failed()) {
            return {};
        }
        TopoDS_Shape result = modifier.ModifiedShape(shape);
        // keep the B-spline conversion for anything this cannot map to a valid shape
        if (!BRepCheck_Analyzer(result).IsValid() && BRepCheck_Analyzer(shape).IsValid()) {
            return {};
        }
        return result;
    }
    catch (const Standard_Failure&) {
        return {};
    }
}
