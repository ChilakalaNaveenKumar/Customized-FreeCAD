// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include "Mod/Sketcher/App/planegcs/Constraints.h"
#include "Mod/Sketcher/App/planegcs/GCS.h"
#include "Mod/Sketcher/App/planegcs/SubSystem.h"

class SystemTest: public GCS::System
{
public:
    size_t getNumberOfConstraints(int tagID = -1)
    {
        return _getNumberOfConstraints(tagID);
    }
};

class GCSTest: public ::testing::Test
{
protected:
    void SetUp() override
    {
        _system = std::make_unique<SystemTest>();
    }

    void TearDown() override
    {
        _system.reset();
    }

    SystemTest* System()
    {
        return _system.get();
    }

private:
    std::unique_ptr<SystemTest> _system;
};

TEST_F(GCSTest, clearConstraints)  // NOLINT
{
    // Arrange
    const size_t numConstraints {100};
    for (size_t i = 0; i < numConstraints; ++i) {
        System()->addConstraint(new GCS::Constraint());
    }
    ASSERT_EQ(numConstraints, System()->getNumberOfConstraints());

    // Act
    System()->clear();

    // Assert
    EXPECT_EQ(0, System()->getNumberOfConstraints());
}

TEST_F(GCSTest, p2pAngleKeepsTag)  // NOLINT
{
    double x1 = 0.0, y1 = 0.0, x2 = 1.0, y2 = 1.0, angle = 0.5;
    GCS::Point p1, p2;
    p1.x = &x1;
    p1.y = &y1;
    p2.x = &x2;
    p2.y = &y2;

    System()->addConstraintP2PAngle(p1, p2, &angle, 5, true);

    EXPECT_EQ(1, System()->getNumberOfConstraints(5));
}

TEST_F(GCSTest, proportionalConstraintSolvesWithRatio)  // NOLINT
{
    double radius = 1.0, diameter = 1.0, five = 5.0;
    System()->addConstraintEqual(&radius, &five, 1, true);
    System()->addConstraintProportional(&radius, &diameter, 0.5, 2, true);
    GCS::VEC_pD unknowns {&radius, &diameter};
    System()->declareUnknowns(unknowns);
    System()->initSolution();

    System()->solve(unknowns);
    System()->applySolution();

    EXPECT_NEAR(radius, 5.0, 1e-6);
    EXPECT_NEAR(diameter, 10.0, 1e-6);
}

TEST_F(GCSTest, subSystemKeepsParameterOrder)  // NOLINT
{
    double values[3] = {1.0, 2.0, 3.0};
    GCS::ConstraintEqual first(&values[0], &values[1]);
    GCS::ConstraintEqual second(&values[1], &values[2]);
    std::vector<GCS::Constraint*> constraints {&first, &second};
    GCS::VEC_pD params {&values[2], &values[0], &values[1]};

    GCS::SubSystem subsystem(constraints, params);

    GCS::VEC_pD result;
    subsystem.getParamList(result);
    EXPECT_EQ(result, params);
}

TEST_F(GCSTest, chainOfEqualConstraintsIsReduced)  // NOLINT
{
    double values[5] = {1.0, 2.0, 3.0, 4.0, 5.0};
    double target = 7.0;
    System()->addConstraintEqual(&values[3], &values[4], 1, true);
    System()->addConstraintEqual(&values[0], &values[1], 2, true);
    System()->addConstraintEqual(&values[2], &values[3], 3, true);
    System()->addConstraintEqual(&values[1], &values[2], 4, true);
    System()->addConstraintEqual(&values[0], &target, 5, true);
    GCS::VEC_pD unknowns {&values[0], &values[1], &values[2], &values[3], &values[4]};
    System()->declareUnknowns(unknowns);
    System()->initSolution();

    System()->solve(unknowns);
    System()->applySolution();

    for (double value : values) {
        EXPECT_NEAR(value, 7.0, 1e-6);
    }
}
