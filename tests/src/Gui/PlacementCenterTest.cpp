// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <Base/Placement.h>
#include <Base/Rotation.h>
#include <Base/Tools.h>

#include "Gui/Placement.h"

using Gui::Dialog::PlacementHandler;

namespace
{
Base::Vector3d apply(const Base::Placement& plm, const Base::Vector3d& pnt)
{
    Base::Vector3d out;
    plm.multVec(pnt, out);
    return out;
}

void expectNear(const Base::Vector3d& a, const Base::Vector3d& b)
{
    EXPECT_NEAR(a.x, b.x, 1e-9);
    EXPECT_NEAR(a.y, b.y, 1e-9);
    EXPECT_NEAR(a.z, b.z, 1e-9);
}
}  // namespace

// GH-6172: a 10 mm box moved to y=30 must rotate about its centre of mass without moving it
TEST(PlacementCenter, translatedBoxRotatesAboutCenterOfMass)
{
    Base::Placement stored(Base::Vector3d(0, 30, 0), Base::Rotation());
    Base::Vector3d globalCom(5, 35, 5);

    auto [center, pos] = PlacementHandler::localCenter(stored, stored, globalCom);
    expectNear(center, Base::Vector3d(5, 5, 5));
    expectNear(pos, Base::Vector3d(0, 30, 0));

    Base::Vector3d localCom(5, 5, 5);
    for (double deg : {0.0, 30.0, 90.0, 180.0}) {
        Base::Rotation rot(Base::Vector3d(1, 0, 0), Base::toRadians(deg));
        expectNear(apply(Base::Placement(pos, rot, center), localCom), globalCom);
    }
}

// an existing rotation: choosing the centre keeps the object where it is
TEST(PlacementCenter, rotatedObjectKeepsPlacement)
{
    Base::Rotation rot0(Base::Vector3d(0, 0, 1), Base::toRadians(90.0));
    Base::Placement stored(Base::Vector3d(10, 0, 0), rot0);
    Base::Vector3d localCom(1, 2, 3);
    Base::Vector3d globalCom = apply(stored, localCom);

    auto [center, pos] = PlacementHandler::localCenter(stored, stored, globalCom);
    expectNear(center, localCom);
    EXPECT_TRUE(Base::Placement(pos, rot0, center).isSame(stored, 1e-9));

    Base::Rotation rot(Base::Vector3d(1, 1, 0), Base::toRadians(45.0));
    expectNear(apply(Base::Placement(pos, rot, center), localCom), globalCom);
}

// selected points: picked on the shown object, which keeps a new axis of the same angle
TEST(PlacementCenter, pickedPointWithNewAxis)
{
    Base::Placement shown(Base::Vector3d(4, -2, 7), Base::Rotation(Base::Vector3d(0, 1, 0), 0.5));
    Base::Placement keep(shown.getPosition(), Base::Rotation(Base::Vector3d(1, 0, 0), 0.5));
    Base::Vector3d picked(3, 8, -1);

    auto [center, pos] = PlacementHandler::localCenter(shown, keep, picked);
    expectNear(apply(shown, center), picked);
    EXPECT_TRUE(Base::Placement(pos, keep.getRotation(), center).isSame(keep, 1e-9));
}
