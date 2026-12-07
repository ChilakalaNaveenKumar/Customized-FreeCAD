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
}  // namespace
