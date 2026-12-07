// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <BRepBuilderAPI_MakeEdge.hxx>
#include <TopoDS_Edge.hxx>
#include <gp_Pnt.hxx>

#include "Mod/TechDraw/App/DrawUtil.h"
#include "Mod/TechDraw/App/DrawViewDimension.h"
#include "src/App/InitApplication.h"

class TestDrawUtil: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }

    static TopoDS_Edge makeEdge(const gp_Pnt& start, const gp_Pnt& end)
    {
        return BRepBuilderAPI_MakeEdge(start, end).Edge();
    }
};

TEST_F(TestDrawUtil, apparentIntersectionAhead)
{
    auto edge0 = makeEdge(gp_Pnt(0, 0, 0), gp_Pnt(1, 0, 0));
    auto edge1 = makeEdge(gp_Pnt(2, -1, 0), gp_Pnt(2, 1, 0));
    gp_Pnt result;

    ASSERT_TRUE(TechDraw::DrawUtil::apparentIntersection(edge0, edge1, result));
    EXPECT_NEAR(result.X(), 2.0, 1e-9);
    EXPECT_NEAR(result.Y(), 0.0, 1e-9);
}

// the lines meet behind the start of the first edge
TEST_F(TestDrawUtil, apparentIntersectionBehind)
{
    auto edge0 = makeEdge(gp_Pnt(0, 0, 0), gp_Pnt(1, 0, 0));
    auto edge1 = makeEdge(gp_Pnt(-2, -1, 0), gp_Pnt(-2, 1, 0));
    gp_Pnt result;

    ASSERT_TRUE(TechDraw::DrawUtil::apparentIntersection(edge0, edge1, result));
    EXPECT_NEAR(result.X(), -2.0, 1e-9);
    EXPECT_NEAR(result.Y(), 0.0, 1e-9);
}

TEST_F(TestDrawUtil, arcAngleIsMeasuredFromTheCentre)
{
    auto angle = TechDraw::DrawViewDimension::getArcAngle(
        Base::Vector3d(0, 0, 0),
        Base::Vector3d(1, 0, 0),
        Base::Vector3d(0, 1, 0)
    );

    EXPECT_NEAR(angle, M_PI / 2.0, 1e-9);
}
