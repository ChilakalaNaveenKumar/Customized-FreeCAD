// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <BRepBuilderAPI_MakeEdge.hxx>
#include <gp_Elips.hxx>

#include "Mod/TechDraw/App/Geometry.h"
#include "src/App/InitApplication.h"

class TestGeometry: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }
};

TEST_F(TestGeometry, copyOfGeometryWithoutEdgeIsValid)
{
    TechDraw::BaseGeom geom;

    auto copy = geom.copy();

    ASSERT_NE(copy, nullptr);
    EXPECT_EQ(copy->getGeomType(), TechDraw::GeomType::NOTDEF);
}

TEST_F(TestGeometry, arcCopyWithoutEdgeDoesNotDowncastBaseGeom)
{
    TechDraw::AOC arc;

    auto copy = arc.copy();

    EXPECT_NE(copy, nullptr);
}

TEST_F(TestGeometry, nearlyRoundEllipseBecomesCircle)
{
    TopoDS_Edge nearCircle = BRepBuilderAPI_MakeEdge(
                                 gp_Elips(gp_Ax2(gp_Pnt(1, 2, 0), gp_Dir(0, 0, 1)), 10.0, 10.0 - 1.0e-9)
    )
                                 .Edge();
    TopoDS_Edge ellipse
        = BRepBuilderAPI_MakeEdge(gp_Elips(gp_Ax2(gp_Pnt(1, 2, 0), gp_Dir(0, 0, 1)), 10.0, 5.0)).Edge();

    auto nearCircleGeom = TechDraw::BaseGeom::baseFactory(nearCircle);
    auto ellipseGeom = TechDraw::BaseGeom::baseFactory(ellipse);

    ASSERT_NE(nearCircleGeom, nullptr);
    ASSERT_NE(ellipseGeom, nullptr);
    EXPECT_EQ(nearCircleGeom->getGeomType(), TechDraw::GeomType::CIRCLE);
    EXPECT_EQ(ellipseGeom->getGeomType(), TechDraw::GeomType::ELLIPSE);
}
