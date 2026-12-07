// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <cmath>

#include <Inventor/SoDB.h>
#include <Inventor/nodes/SoOrthographicCamera.h>
#include <Inventor/nodes/SoPerspectiveCamera.h>
#include <Gui/Navigation/NavigationStyle.h>

#include <src/App/InitApplication.h>

namespace
{
class ZoomProbe: public Gui::InventorNavigationStyle
{
public:
    using NavigationStyle::zoom;
};

class NavigationStyleZoom: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
        SoDB::init();
    }
};
}  // namespace

// GH-29619: zooming out without end must not make the camera infinite.
TEST_F(NavigationStyleZoom, zoomingOutKeepsAnOrthographicCameraFinite)
{
    ZoomProbe style;
    auto cam = new SoOrthographicCamera;
    cam->ref();
    cam->height = 10.0F;

    for (int i = 0; i < 500; ++i) {
        style.zoom(cam, 1.0F);
    }

    EXPECT_TRUE(std::isfinite(cam->height.getValue()));
    EXPECT_GT(cam->height.getValue(), 1.0e6F);
    cam->unref();
}

TEST_F(NavigationStyleZoom, zoomingOutKeepsAPerspectiveCameraFinite)
{
    ZoomProbe style;
    auto cam = new SoPerspectiveCamera;
    cam->ref();
    cam->focalDistance = 10.0F;
    cam->position.setValue(0.0F, 0.0F, 10.0F);

    for (int i = 0; i < 500; ++i) {
        style.zoom(cam, 1.0F);
    }

    EXPECT_TRUE(std::isfinite(cam->focalDistance.getValue()));
    EXPECT_TRUE(std::isfinite(cam->position.getValue().length()));
    cam->unref();
}

// PIT-P0307: switching the navigation style keeps sensitivity and cursor reset
TEST_F(NavigationStyleZoom, switchingStyleKeepsSensitivityAndCursorReset)
{
    Gui::InventorNavigationStyle previous;
    previous.setSensitivity(7.5F);
    previous.setResetCursorPosition(true);

    Gui::CADNavigationStyle next;
    static_cast<Gui::NavigationStyle&>(next) = previous;  // as View3DInventorViewer::setNavigationType

    EXPECT_FLOAT_EQ(next.getSensitivity(), 7.5F);
    EXPECT_TRUE(next.isResetCursorPosition());
}
