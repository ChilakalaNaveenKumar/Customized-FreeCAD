// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <App/Application.h>
#include <Base/Parameter.h>

#include "Mod/TechDraw/App/LineGenerator.h"
#include "Mod/TechDraw/App/LineNameEnum.h"
#include "Mod/TechDraw/App/Preferences.h"
#include "src/App/InitApplication.h"

class TestLineStandard: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }

    static void useStandard(int index)
    {
        auto group = App::GetApplication()
                         .GetUserParameter()
                         .GetGroup("BaseApp/Preferences/Mod/TechDraw")
                         ->GetGroup("Standards");
        group->SetInt("LineStandard", index);
    }
};

// the preference indexes the sorted standard files: ANSI, ASME, ISO
TEST_F(TestLineStandard, qtDotLineFollowsStandardFileOrder)
{
    useStandard(1);  // ASME
    EXPECT_EQ(TechDraw::LineGenerator::fromQtStyle(Qt::DotLine), 16);

    useStandard(2);  // ISO
    EXPECT_EQ(TechDraw::LineGenerator::fromQtStyle(Qt::DotLine), 7);

    useStandard(0);  // ANSI
    EXPECT_EQ(TechDraw::LineGenerator::fromQtStyle(Qt::DotLine), 2);
}

// index 0 is the first standard (ANSI) and has a context too
TEST_F(TestLineStandard, translationContextIncludesFirstStandard)
{
    EXPECT_EQ(TechDraw::LineName::translationContext(0), "ANSILineTypeEnum");
    EXPECT_EQ(TechDraw::LineName::translationContext(2), "ISOLineTypeEnum");
    EXPECT_TRUE(TechDraw::LineName::translationContext(3).empty());
}

// an out of range stored line standard must not throw
TEST_F(TestLineStandard, outOfRangeStandardIsHandled)
{
    useStandard(99);

    EXPECT_NO_THROW(TechDraw::Preferences::currentLineDefFile());
    EXPECT_NO_THROW(TechDraw::Preferences::currentElementDefFile());
    useStandard(1);
}
