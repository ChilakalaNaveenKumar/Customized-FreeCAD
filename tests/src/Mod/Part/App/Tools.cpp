// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <BRepBuilderAPI_MakeFace.hxx>
#include <Geom_CylindricalSurface.hxx>
#include <Precision.hxx>
#include <gp_Ax3.hxx>
#include <BRepMesh_IncrementalMesh.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeSphere.hxx>
#include <BRepTools.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <IMeshTools_Parameters.hxx>
#include <Poly_Triangulation.hxx>
#include <TopExp_Explorer.hxx>
#include <TopLoc_Location.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>

#include <App/Application.h>
#include <Base/Tools.h>
#include <Base/Exception.h>
#include <Mod/Part/App/GizmoHelper.h>
#include <Mod/Part/App/Tools.h>
#include <Mod/Part/App/TopoShape.h>
#include <src/App/InitApplication.h>

namespace
{

TopoDS_Edge findEdgeWithoutCurve(const TopoDS_Shape& shape)
{
    for (TopExp_Explorer xp(shape, TopAbs_EDGE); xp.More(); xp.Next()) {
        const TopoDS_Edge& edge = TopoDS::Edge(xp.Current());
        double first = 0.0;
        double last = 0.0;
        if (BRep_Tool::Curve(edge, first, last).IsNull()) {
            return edge;
        }
    }
    return {};
}

}  // namespace

class PartToolsTest: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }

    // A countersink cut into a board: runs to its apex, and BRepMesh chokes on it.
    static TopoDS_Shape loadCountersinkCone()
    {
        TopoDS_Shape shape;
        BRep_Builder builder;
        const std::string path = App::Application::getHomePath()
            + "/tests/brepfiles/countersink_cone.brep";
        BRepTools::Read(shape, path.c_str(), builder);
        return shape;
    }

    static void meshLikeTheViewProvider(const TopoDS_Shape& shape)
    {
        IMeshTools_Parameters params;
        params.Deflection = Part::Tools::getDeflection(shape, 0.2);
        params.Relative = Standard_False;
        params.Angle = Base::toRadians(28.65);
        params.InParallel = Standard_True;
        params.AllowQualityDecrease = Standard_True;

        BRepTools::Clean(shape, Standard_True);
        BRepMesh_IncrementalMesh(shape, params);
    }
};

TEST_F(PartToolsTest, testAnUnmeshableFaceLeavesItsDegenerateEdgeBare)
{
    // The only route that hands polygonOfEdge a degenerate edge. Asserted, so
    // that an OCCT mesher fix fails here rather than silently gutting the test.
    const TopoDS_Shape face = loadCountersinkCone();
    ASSERT_FALSE(face.IsNull());
    meshLikeTheViewProvider(face);

    TopLoc_Location loc;
    ASSERT_TRUE(BRep_Tool::Triangulation(TopoDS::Face(face), loc).IsNull());

    // The fallback builds a new face, which no original edge has a polygon against.
    const Handle(Poly_Triangulation) mesh = Part::Tools::triangulationOfFace(TopoDS::Face(face));
    const TopoDS_Edge degenerate = findEdgeWithoutCurve(face);
    ASSERT_FALSE(degenerate.IsNull());
    EXPECT_TRUE(BRep_Tool::PolygonOnTriangulation(degenerate, mesh, loc).IsNull());
}

TEST_F(PartToolsTest, testFallbackMeshFollowsTheRequestedDeflection)
{
    // GH-12522, GH-25134: the fallback meshed with a fixed 0.005 mm, a huge mesh on big faces
    Handle(Geom_CylindricalSurface) surface = new Geom_CylindricalSurface(gp_Ax3(), 1000.0);
    const TopoDS_Face face = BRepBuilderAPI_MakeFace(surface, Precision::Confusion()).Face();
    TopLoc_Location loc;
    ASSERT_TRUE(BRep_Tool::Triangulation(face, loc).IsNull());

    const Handle(Poly_Triangulation) relative = Part::Tools::triangulationOfFace(face);
    ASSERT_FALSE(relative.IsNull());
    EXPECT_LT(relative->NbNodes(), 500);

    const Handle(Poly_Triangulation) coarse = Part::Tools::triangulationOfFace(face, 5.0, 0.5);
    const Handle(Poly_Triangulation) fine = Part::Tools::triangulationOfFace(face, 0.5, 0.5);
    ASSERT_FALSE(coarse.IsNull());
    ASSERT_FALSE(fine.IsNull());
    EXPECT_LT(coarse->NbNodes(), fine->NbNodes());
}

TEST_F(PartToolsTest, testAnEdgeWithoutACurveYieldsNoPolygon)
{
    // A pole is the cheapest degenerate edge, and stays one whatever the mesher does.
    const TopoDS_Shape sphere = BRepPrimAPI_MakeSphere(10.0).Shape();
    const TopoDS_Edge pole = findEdgeWithoutCurve(sphere);
    ASSERT_FALSE(pole.IsNull());

    TopLoc_Location loc;
    const Handle(Poly_Polygon3D) poly = Part::Tools::polygonOfEdge(pole, loc);

    EXPECT_TRUE(poly.IsNull());
}

TEST_F(PartToolsTest, testIsConcaveWithoutIntersectionIsFalse)
{
    TopoDS_Shape sphere = BRepPrimAPI_MakeSphere(1.0).Shape();
    TopExp_Explorer xp(sphere, TopAbs_FACE);
    ASSERT_TRUE(xp.More());
    const TopoDS_Face face = TopoDS::Face(xp.Current());

    EXPECT_FALSE(Part::Tools::isConcave(face, gp_Pnt(100.0, 100.0, 0.0), gp_Dir(0.0, 0.0, 1.0)));
}

TEST_F(PartToolsTest, testAdjacentFacesOfAFreeEdgeThrow)
{
    Part::TopoShape box(BRepPrimAPI_MakeBox(1.0, 1.0, 1.0).Shape());
    Part::TopoShape edge = box.getSubTopoShape(TopAbs_EDGE, 1);
    EXPECT_NO_THROW(getAdjacentFacesFromEdge(edge, box));

    Part::TopoShape face(BRepBuilderAPI_MakeFace(gp_Pln(), -1.0, 1.0, -1.0, 1.0).Face());
    Part::TopoShape freeEdge = face.getSubTopoShape(TopAbs_EDGE, 1);
    EXPECT_THROW(getAdjacentFacesFromEdge(freeEdge, face), Base::RuntimeError);
}
