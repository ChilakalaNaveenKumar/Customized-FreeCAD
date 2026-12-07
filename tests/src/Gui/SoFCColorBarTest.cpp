// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <Inventor/SoDB.h>

#include <Gui/SoFCColorBar.h>
#include <Gui/SoFCDB.h>
#include <src/App/InitApplication.h>

namespace Gui
{
struct SoFCColorBarTestAccess
{
    static float boundingWidth(SoFCColorBar& bar, const SbVec2s& size)
    {
        return bar.getBoundingWidth(size);
    }
};
}  // namespace Gui

namespace
{
class SoFCColorBarTest: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
        SoDB::init();
        Gui::SoFCDB::init();
    }
};

// GH-30441: the label width cached for one viewport (e.g. the thumbnail rendered on
// save) must not be reused for another viewport size
TEST_F(SoFCColorBarTest, boundingWidthFollowsViewportSize)
{
    auto bar = new Gui::SoFCColorBar;
    bar->ref();
    const float large = Gui::SoFCColorBarTestAccess::boundingWidth(*bar, SbVec2s(1600, 1000));
    const float small = Gui::SoFCColorBarTestAccess::boundingWidth(*bar, SbVec2s(128, 128));
    const float largeAgain = Gui::SoFCColorBarTestAccess::boundingWidth(*bar, SbVec2s(1600, 1000));
    bar->unref();

    EXPECT_NE(large, small);
    EXPECT_FLOAT_EQ(large, largeAgain);
}
// GH-30838: a bitmap Helvetica cannot be sized by Coin, so the labels were not drawn
TEST_F(SoFCColorBarTest, labelFontNamesSkipBitmapFamilies)
{
    const auto none = [](const std::string&) {
        return false;
    };
    EXPECT_EQ(Gui::SoFCColorBar::labelFontNames(none, "Sans"), "Helvetica,Arial,Times New Roman");

    const auto helvetica = [](const std::string& name) {
        return name == "Helvetica";
    };
    EXPECT_EQ(Gui::SoFCColorBar::labelFontNames(helvetica, "Sans"), "Sans,Arial,Times New Roman");

    const auto all = [](const std::string&) {
        return true;
    };
    EXPECT_EQ(Gui::SoFCColorBar::labelFontNames(all, "Sans"), "Sans");
}
}  // namespace
