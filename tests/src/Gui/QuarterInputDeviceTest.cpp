// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <QPointF>

#include <Gui/Quarter/devices/InputDevice.h>

using SIM::Coin3D::Quarter::InputDevice;

// GH-32898: flip to Coin's bottom-up origin in device pixels, matching the viewport size
TEST(QuarterInputDevice, topAndBottomRowsMapToTheDeviceViewportEdges)
{
    const SbVec2s logicalSize(300, 400);  // Coin viewport: 750 x 1000 device pixels
    const qreal dpr = 2.5;
    EXPECT_EQ(InputDevice::toDevicePixelPosition(QPointF(0.0, 0.0), logicalSize, dpr)[1], 999);
    EXPECT_EQ(InputDevice::toDevicePixelPosition(QPointF(0.0, 399.6), logicalSize, dpr)[1], 0);
}

TEST(QuarterInputDevice, unscaledMappingIsUnchanged)
{
    const SbVec2s logicalSize(300, 400);
    const SbVec2s pos = InputDevice::toDevicePixelPosition(QPointF(10.0, 20.0), logicalSize, 1.0);
    EXPECT_EQ(pos[0], 10);
    EXPECT_EQ(pos[1], 379);
}
