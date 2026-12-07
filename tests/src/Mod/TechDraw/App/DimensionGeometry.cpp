// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include "Mod/TechDraw/App/DimensionGeometry.h"
#include "src/App/InitApplication.h"

class TestDimensionGeometry: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }
};

// copying a pair without extension line overrides must not create overrides
TEST_F(TestDimensionGeometry, pointPairCopyKeepsFollowingTheBasePoints)
{
    TechDraw::pointPair original(Base::Vector3d(1, 2, 3), Base::Vector3d(4, 5, 6));
    TechDraw::pointPair copy(original);

    copy.first(Base::Vector3d(9, 9, 9));
    TechDraw::pointPair assigned;
    assigned = original;
    assigned.second(Base::Vector3d(7, 7, 7));

    EXPECT_EQ(copy.extensionLineFirst(), Base::Vector3d(9, 9, 9));
    EXPECT_EQ(assigned.extensionLineSecond(), Base::Vector3d(7, 7, 7));
}

TEST_F(TestDimensionGeometry, pointPairCopyKeepsOverrides)
{
    TechDraw::pointPair original(
        Base::Vector3d(1, 2, 3),
        Base::Vector3d(4, 5, 6),
        Base::Vector3d(10, 20, 30),
        Base::Vector3d(40, 50, 60)
    );
    TechDraw::pointPair copy(original);

    EXPECT_EQ(copy.extensionLineFirst(), Base::Vector3d(10, 20, 30));
    EXPECT_EQ(copy.extensionLineSecond(), Base::Vector3d(40, 50, 60));
}
