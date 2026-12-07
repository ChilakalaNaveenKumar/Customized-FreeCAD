// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <numbers>

#include <Inventor/SoDB.h>
#include <Inventor/fields/SoSFVec3f.h>

#include <Gui/ArcEngine.h>

namespace
{
SbVec3f midpointFor(float angle)
{
    SoDB::init();
    Gui::ArcEngine::initClass();
    auto engine = new Gui::ArcEngine;
    engine->ref();
    engine->radius.setValue(2.0F);
    engine->deviation.setValue(0.01F);
    engine->angle.setValue(angle);
    SoSFVec3f midpoint;
    midpoint.connectFrom(&engine->midpoint);
    SbVec3f value = midpoint.getValue();
    midpoint.disconnect();
    engine->unref();
    return value;
}
}  // namespace

// PIT-P0147: the midpoint of a clockwise (negative) arc lies below the x axis
TEST(ArcEngine, midpointFollowsTheAngleSign)
{
    constexpr float quarter = std::numbers::pi_v<float> / 2.0F;
    SbVec3f ccw = midpointFor(quarter);
    SbVec3f cw = midpointFor(-quarter);
    EXPECT_GT(ccw[1], 1.0F);
    EXPECT_LT(cw[1], -1.0F);
    EXPECT_NEAR(cw[0], ccw[0], 1e-5F);
}
