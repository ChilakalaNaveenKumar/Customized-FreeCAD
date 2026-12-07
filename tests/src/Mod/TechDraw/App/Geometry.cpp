// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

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
