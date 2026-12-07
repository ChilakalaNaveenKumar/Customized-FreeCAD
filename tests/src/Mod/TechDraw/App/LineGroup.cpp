// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include "Mod/TechDraw/App/LineGroup.h"
#include "src/App/InitApplication.h"

class TestLineGroup: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }
};

TEST_F(TestLineGroup, splitReadsWeights)
{
    auto values = TechDraw::LineGroup::split("*Default,0.35,0.5,0.7,1.4");

    ASSERT_EQ(values.size(), 4U);
    EXPECT_DOUBLE_EQ(values[3], 1.4);
}

// a number too large for a double is a bad cell, not an exception
TEST_F(TestLineGroup, splitToleratesOutOfRangeNumbers)
{
    std::vector<double> values;

    EXPECT_NO_THROW(values = TechDraw::LineGroup::split("*Default,0.35,1e999,0.7,1.4"));
    ASSERT_EQ(values.size(), 4U);
    EXPECT_DOUBLE_EQ(values[1], 0.0);
}
