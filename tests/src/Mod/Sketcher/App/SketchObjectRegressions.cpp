// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <algorithm>
#include <cmath>

#include <FCConfig.h>

#include <App/Document.h>
#include <App/Expression.h>
#include <App/ObjectIdentifier.h>
#include <Base/Exception.h>
#include <Mod/Part/App/FeaturePartBox.h>
#include <Mod/Sketcher/App/GeoEnum.h>
#include <Mod/Sketcher/App/SketchAnalysis.h>
#include <Mod/Sketcher/App/SketchObject.h>
#include "SketcherTestHelpers.h"

using namespace Sketcher;
using SketcherTestHelpers::countConstraintsOfType;

namespace
{
int addLine(SketchObject* obj, double x1, double y1, double x2, double y2)
{
    Part::GeomLineSegment line;
    line.setPoints(Base::Vector3d(x1, y1, 0.0), Base::Vector3d(x2, y2, 0.0));
    return obj->addGeometry(&line);
}
}  // namespace

TEST_F(SketchObjectTest, testDelGeometryOnExternalGeoIdDeletesThatGeometry)
{
    auto* doc = getObject()->getDocument();
    auto box = doc->addObject("Part::Box");
    doc->recompute();
    getObject()->addExternal(box, "Edge6");
    getObject()->addExternal(box, "Edge4");
    ASSERT_EQ(getObject()->ExternalGeometry.getSize(), 2);

    getObject()->delGeometry(GeoEnum::RefExt);

    // the first external (Edge6) is gone, the second remains
    ASSERT_EQ(getObject()->ExternalGeometry.getSize(), 1);
    EXPECT_EQ(getObject()->ExternalGeometry.getSubValues()[0], "Edge4");
}

TEST_F(SketchObjectTest, testAddCopyOfConstraintsCopiesExpressions)
{
    auto* doc = getObject()->getDocument();
    auto* other = static_cast<SketchObject*>(doc->addObject("Sketcher::SketchObject"));
    int geo = addLine(getObject(), 0, 0, 10, 0);
    auto* dist = new Constraint();
    dist->Type = Distance;
    dist->First = geo;
    dist->setValue(10.0);
    int cid = getObject()->addConstraint(dist);
    delete dist;
    getObject()->setExpression(
        getObject()->Constraints.createPath(cid),
        App::Expression::parse(getObject(), "2 + 3")
    );
    addLine(other, 0, 0, 5, 5);

    int last = other->addCopyOfConstraints(*getObject());

    auto info = other->getExpression(other->Constraints.createPath(last));
    EXPECT_TRUE(info.expression != nullptr);
}

TEST_F(SketchObjectTest, testChamferWithoutTrimConstrainsLineEnds)
{
    int l1 = addLine(getObject(), 0, 0, 10, 0);
    int l2 = addLine(getObject(), 0, 0, 0, 10);
    auto* coinc = new Constraint();
    coinc->Type = Coincident;
    coinc->First = l1;
    coinc->FirstPos = PointPos::start;
    coinc->Second = l2;
    coinc->SecondPos = PointPos::start;
    getObject()->addConstraint(coinc);
    delete coinc;
    int numCstr = getObject()->Constraints.getSize();

    int res = getObject()->fillet(
        l1,
        l2,
        Base::Vector3d(5, 0, 0),
        Base::Vector3d(0, 5, 0),
        2.0,
        false,
        false,
        true
    );

    ASSERT_EQ(res, 0);
    ASSERT_EQ(getObject()->Constraints.getSize(), numCstr + 2);
    for (int i = numCstr; i < numCstr + 2; i++) {
        auto* c = getObject()->Constraints[i];
        EXPECT_EQ(c->Type, Coincident);
        EXPECT_NE(c->FirstPos, PointPos::none);
    }
}

TEST_F(SketchObjectTest, testMissingCoincidenceDetectedWithOtherConstraintTypes)
{
    int l1 = addLine(getObject(), 0, 0, 10, 0);
    int l2 = addLine(getObject(), 10, 0, 10, 10);
    auto* horiz = new Constraint();
    horiz->Type = Horizontal;
    horiz->First = l1;
    horiz->FirstPos = PointPos::end;
    horiz->Second = l2;
    horiz->SecondPos = PointPos::start;
    getObject()->addConstraint(horiz);
    delete horiz;

    SketchAnalysis analysis(getObject());

    EXPECT_EQ(analysis.detectMissingPointOnPointConstraints(0.001, true), 1);
}

TEST_F(SketchObjectTest, testJoinRejectsInvalidPointPosition)
{
    int l1 = addLine(getObject(), 0, 0, 10, 0);
    int l2 = addLine(getObject(), 10, 0, 10, 10);

    EXPECT_THROW(getObject()->join(l1, PointPos::mid, l2, PointPos::start), Base::ValueError);
    EXPECT_THROW(getObject()->join(l1, PointPos::end, l2, PointPos::mid), Base::ValueError);
}

TEST_F(SketchObjectTest, testAddCopyWithoutConstrainedDisplacementAddsNoConstructionLines)
{
    Part::GeomCircle circle;
    SketcherTestHelpers::setupCircle(circle);
    int geoId = getObject()->addGeometry(&circle);

    getObject()->addCopy({geoId}, Base::Vector3d(10, 0, 0), false, false, 2, 1, false, 1.0);

    EXPECT_EQ(getObject()->getHighestCurveIndex(), 1);
    EXPECT_EQ(getObject()->Constraints.getSize(), 0);
}

TEST_F(SketchObjectTest, testAddCopyWithConstrainedDisplacementAddsConstructionLine)
{
    Part::GeomCircle circle;
    SketcherTestHelpers::setupCircle(circle);
    int geoId = getObject()->addGeometry(&circle);

    getObject()->addCopy({geoId}, Base::Vector3d(10, 0, 0), false, false, 2, 1, true, 1.0);

    EXPECT_EQ(getObject()->getHighestCurveIndex(), 2);
}

TEST_F(SketchObjectTest, testMoveWholeBSplineTranslatesAllPoles)
{
    auto bsp = SketcherTestHelpers::createTypicalNonPeriodicBSpline();
    int geoId = getObject()->addGeometry(bsp.get());
    auto before
        = static_cast<const Part::GeomBSplineCurve*>(getObject()->getGeometry(geoId))->getPoles();
    Base::Vector3d centroid;
    for (auto& p : before) {
        centroid += p;
    }
    centroid /= static_cast<double>(before.size());
    Base::Vector3d target = centroid + Base::Vector3d(3.0, -2.0, 0.0);

    getObject()->moveGeometry(geoId, PointPos::none, target, false, true);

    auto after
        = static_cast<const Part::GeomBSplineCurve*>(getObject()->getGeometry(geoId))->getPoles();
    ASSERT_EQ(after.size(), before.size());
    for (std::size_t i = 0; i < before.size(); i++) {
        EXPECT_NEAR(after[i].x - before[i].x, 3.0, 1e-6);
        EXPECT_NEAR(after[i].y - before[i].y, -2.0, 1e-6);
    }
}

TEST_F(SketchObjectTest, testRelativeMoveWithNothingToMoveDoesNotWriteOutOfBounds)
{
    addLine(getObject(), 0, 0, 10, 0);

    getObject()->moveGeometries({}, Base::Vector3d(1, 1, 0), true, true);

    SUCCEED();
}

TEST_F(SketchObjectTest, testGeoListVertexIndexNumbersFirstExternalGeometry)
{
    auto* doc = getObject()->getDocument();
    auto box = doc->addObject("Part::Box");
    doc->recompute();
    addLine(getObject(), 0, 0, 10, 0);
    getObject()->addExternal(box, "Edge6");

    auto geoList = getObject()->getGeoListFacade();

    auto first = geoList.getGeoElementIdFromVertexId(2);
    EXPECT_EQ(first.GeoId, GeoEnum::RefExt);
    EXPECT_EQ(geoList.getVertexIdFromGeoElementId(first), 2);
    EXPECT_EQ(geoList.getVertexIdFromGeoElementId(GeoElementId(0, PointPos::end)), 1);
}

TEST_F(SketchObjectTest, testAddCopyCopiesThreeElementConstraints)
{
    int axis = addLine(getObject(), 0, -5, 0, 5);
    int line1 = addLine(getObject(), 2, 0, 3, 1);
    int line2 = addLine(getObject(), -2, 0, -3, 1);
    auto* symm = new Constraint();
    symm->Type = Symmetric;
    symm->First = line1;
    symm->FirstPos = PointPos::start;
    symm->Second = line2;
    symm->SecondPos = PointPos::start;
    symm->Third = axis;
    getObject()->addConstraint(symm);
    delete symm;

    getObject()->addCopy({axis, line1, line2}, Base::Vector3d(20, 0, 0), false, false, 2, 1, false, 1.0);

    EXPECT_EQ(countConstraintsOfType(getObject(), Symmetric), 2);
}

TEST_F(SketchObjectTest, testDraggedPointOnCircleFollowsTheCursorWithoutJumping)
{
    auto* obj = getObject();
    Part::GeomCircle circle;
    circle.setCenter(Base::Vector3d(0, 0, 0));
    circle.setRadius(10.0);
    int circleId = obj->addGeometry(&circle);
    Part::GeomPoint point(Base::Vector3d(10, 0, 0));
    int pointId = obj->addGeometry(&point);
    auto addConstraint =
        [&](ConstraintType type, int first, PointPos firstPos, int second, PointPos secondPos) {
            auto* c = new Constraint();
            c->Type = type;
            c->First = first;
            c->FirstPos = firstPos;
            c->Second = second;
            c->SecondPos = secondPos;
            obj->addConstraint(c);
            delete c;
        };
    addConstraint(Coincident, circleId, PointPos::mid, GeoEnum::RtPnt, PointPos::start);
    addConstraint(PointOnObject, pointId, PointPos::start, circleId, PointPos::none);
    auto* radius = new Constraint();
    radius->Type = Radius;
    radius->First = circleId;
    radius->setValue(10.0);
    obj->addConstraint(radius);
    delete radius;
    obj->solve();

    ASSERT_EQ(obj->initTemporaryMove(pointId, PointPos::start), 0);
    double previous = 0.0;
    double worstStep = 0.0;
    for (int degrees = 0; degrees <= 360; degrees += 3) {
        double a = (degrees + 1.0) * M_PI / 180.0;
        obj->moveGeometryTemporary(pointId, PointPos::start, Base::Vector3d(14 * cos(a), 14 * sin(a), 0));
        Base::Vector3d p = obj->getSolvedSketch().getPoint(pointId, PointPos::start);
        double now = atan2(p.y, p.x);
        if (degrees > 0) {
            double d = std::fabs(std::remainder(now - previous, 2 * M_PI));
            worstStep = std::max(worstStep, d);
        }
        previous = now;
    }
    // 3 degree cursor steps (GH-25031): the point must not flip to the far side of the circle
    EXPECT_LT(worstStep, 20.0 * M_PI / 180.0);
}

TEST_F(SketchObjectTest, testTangencyBetweenTheEndsOfOneBSplineMakesTheEndTangentsParallel)
{
    // GH-12653: both ends of the same B-spline share one point, so the end must be told from the start
    auto* obj = getObject();
    std::vector<Base::Vector3d> poles {
        Base::Vector3d(0, 0, 0),
        Base::Vector3d(10, 2, 0),
        Base::Vector3d(20, 10, 0),
        Base::Vector3d(5, 12, 0),
        Base::Vector3d(-5, 6, 0),
        Base::Vector3d(0, 0, 0)
    };
    Part::GeomBSplineCurve spline(poles, {1, 1, 1, 1, 1, 1}, {0, 1, 2, 3}, {4, 1, 1, 4}, 3);
    int id = obj->addGeometry(&spline);
    auto* tangent = new Constraint();
    tangent->Type = Tangent;
    tangent->First = id;
    tangent->FirstPos = PointPos::start;
    tangent->Second = id;
    tangent->SecondPos = PointPos::end;
    obj->addConstraint(tangent);
    delete tangent;

    obj->solve();

    auto* solved = static_cast<const Part::GeomBSplineCurve*>(obj->getGeometry(id));
    auto p = solved->getPoles();
    Base::Vector3d startTangent = p[1] - p[0];
    Base::Vector3d endTangent = p[p.size() - 1] - p[p.size() - 2];
    double cross = startTangent.x * endTangent.y - startTangent.y * endTangent.x;
    EXPECT_NEAR(cross / (startTangent.Length() * endTangent.Length()), 0.0, 1e-6);
}

TEST_F(SketchObjectTest, testTangencyAtAnInteriorPointOfABSplineSolvesWithoutNaN)
{
    // PIT-P0677: the normal of a B-spline is not known at an interior point
    auto* obj = getObject();
    std::vector<Base::Vector3d> poles {
        Base::Vector3d(0, 0, 0),
        Base::Vector3d(10, 8, 0),
        Base::Vector3d(20, 8, 0),
        Base::Vector3d(30, 0, 0)
    };
    Part::GeomBSplineCurve spline(poles, {1, 1, 1, 1}, {0, 1}, {4, 4}, 3);
    int splineId = obj->addGeometry(&spline);
    int lineId = addLine(obj, 5, 7, 25, 7);
    Part::GeomPoint point(Base::Vector3d(15, 6, 0));
    int pointId = obj->addGeometry(&point);
    auto add = [&](ConstraintType type,
                   int first,
                   PointPos firstPos,
                   int second,
                   PointPos secondPos,
                   int third = -2000,
                   PointPos thirdPos = PointPos::none) {
        auto* c = new Constraint();
        c->Type = type;
        c->First = first;
        c->FirstPos = firstPos;
        c->Second = second;
        c->SecondPos = secondPos;
        c->Third = third;
        c->ThirdPos = thirdPos;
        obj->addConstraint(c);
        delete c;
    };
    add(PointOnObject, pointId, PointPos::start, splineId, PointPos::none);
    add(PointOnObject, pointId, PointPos::start, lineId, PointPos::none);
    add(Tangent, lineId, PointPos::none, splineId, PointPos::none, pointId, PointPos::start);

    obj->solve();

    for (int id : {splineId, lineId}) {
        auto* geo = obj->getGeometry(id);
        if (auto* l = dynamic_cast<const Part::GeomLineSegment*>(geo)) {
            EXPECT_FALSE(std::isnan(l->getStartPoint().x));
            EXPECT_FALSE(std::isnan(l->getEndPoint().y));
        }
        else {
            for (auto& p : static_cast<const Part::GeomBSplineCurve*>(geo)->getPoles()) {
                EXPECT_FALSE(std::isnan(p.x) || std::isnan(p.y));
            }
        }
    }
}
