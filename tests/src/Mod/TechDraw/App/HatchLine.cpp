// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include "Mod/TechDraw/App/HatchLine.h"
#include "src/App/InitApplication.h"

class TestHatchLine: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }
};

// a 180 degree PAT line is horizontal, like a 0 degree line
TEST_F(TestHatchLine, halfTurnLineIsHorizontal)
{
    std::string spec {"180, 0, 0, 0, 5"};
    TechDraw::PATLineSpec line(spec);

    EXPECT_DOUBLE_EQ(line.getIntervalX(), 0.0);
    EXPECT_DOUBLE_EQ(line.getIntervalY(), 5.0);
}

// a number too large for a double in a pattern file is a bad cell, not an exception
TEST_F(TestHatchLine, outOfRangeNumberIsToleratedInPatternLine)
{
    std::string spec {"45, 0, 0, 1e999, 5"};

    EXPECT_NO_THROW(TechDraw::PATLineSpec line(spec));
}
