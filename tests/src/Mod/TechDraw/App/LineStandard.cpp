// SPDX-License-Identifier: LGPL-2.1-or-later

#include <filesystem>
#include <fstream>

#include <gtest/gtest.h>

#include <App/Application.h>
#include <Base/Exception.h>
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

// rows of empty cells, or a lone carriage return, must not break loading a line standard
TEST_F(TestLineStandard, malformedDefinitionRowsAreSkipped)
{
    namespace fs = std::filesystem;
    fs::path dir = fs::temp_directory_path() / "td_linedef_test";
    fs::create_directories(dir);
    {
        std::ofstream(dir / "ISO.128.20.1996.LineDef.csv")
            << "1,Continuous,n/a\r\n\r\n,,,\r\n7\r\n2,Dashed,Gap,Dash\r\n";
        std::ofstream(dir / "ISO.128.20.1996.ElementDef.csv")
            << "Gap,2\r\n\r\njunk\r\nDash,8,x\r\nDot,1\r\n";
    }
    auto files = App::GetApplication()
                     .GetUserParameter()
                     .GetGroup("BaseApp/Preferences/Mod/TechDraw")
                     ->GetGroup("Files");
    const std::string location = dir.string() + "/";
    files->SetASCII("LineDefLocation", location.c_str());
    files->SetASCII("LineElementLocation", location.c_str());
    useStandard(0);

    try {
        TechDraw::LineGenerator generator;
        generator.getLinePen(2, 0.5);
    }
    catch (const Base::Exception& e) {
        ADD_FAILURE() << e.what();
    }
    catch (const std::exception& e) {
        ADD_FAILURE() << e.what();
    }

    files->RemoveASCII("LineDefLocation");
    files->RemoveASCII("LineElementLocation");
    useStandard(1);
    fs::remove_all(dir);
}
