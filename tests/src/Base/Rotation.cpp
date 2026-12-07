#include <gtest/gtest.h>
#include <Base/Exception.h>
#include <Base/Matrix.h>
#include <Base/Rotation.h>

#include <cmath>
#include <random>


// NOLINTBEGIN(cppcoreguidelines-avoid-magic-numbers,readability-magic-numbers)
TEST(Rotation, TestNonUniformScaleLeft)
{
    Base::Rotation rot;
    rot.setYawPitchRoll(45.0, 0.0, 0.0);

    Base::Matrix4D mat;
    rot.getValue(mat);

    Base::Matrix4D scale;
    scale.scale(1.0, std::sqrt(3.0), 1.0);

    Base::Rotation scaled_rot(scale * mat);

    rot.setYawPitchRoll(60.0, 0.0, 0.0);
    EXPECT_EQ(scaled_rot.isSame(rot, 1.0e-7), true);
    EXPECT_EQ(rot.isSame(scaled_rot, 1.0e-7), true);
}

TEST(Rotation, TestNonUniformScaleRight)
{
    Base::Rotation rot;
    rot.setYawPitchRoll(20.0, 0.0, 0.0);

    Base::Matrix4D mat;
    rot.getValue(mat);

    Base::Matrix4D scale;
    scale.scale(2.0, 3.0, 4.0);

    Base::Rotation scaled_rot(mat * scale);

    EXPECT_EQ(scaled_rot.isSame(rot, 1.0e-7), true);
    EXPECT_EQ(rot.isSame(scaled_rot, 1.0e-7), true);
}

TEST(Rotation, TestUniformScaleGT1)
{
    Base::Rotation rot;
    rot.setYawPitchRoll(20.0, 0.0, 0.0);

    Base::Matrix4D mat;
    rot.getValue(mat);

    Base::Matrix4D scale;
    scale.scale(3.0, 3.0, 3.0);

    Base::Rotation scaled_rot(mat * scale);

    EXPECT_EQ(scaled_rot.isSame(rot, 1.0e-7), true);
    EXPECT_EQ(rot.isSame(scaled_rot, 1.0e-7), true);
}

TEST(Rotation, TestUniformScaleLT1)
{
    Base::Matrix4D mat;
    mat.scale(0.5);

    Base::Rotation scaled_rot(mat);

    EXPECT_EQ(scaled_rot.isSame(scaled_rot, 1.0e-7), true);
}

TEST(Rotation, TestRotationDecompose)
{
    Base::Matrix4D mat;
    mat.setCol(0, Base::Vector3d {1, 0, 0});
    mat.setCol(1, Base::Vector3d {1, 1, 0});
    mat.setCol(2, Base::Vector3d {0, 0, 1});

    // decompose rotation part
    EXPECT_TRUE(Base::Rotation {mat}.isIdentity());
}
// NOLINTEND(cppcoreguidelines-avoid-magic-numbers,readability-magic-numbers)

// PIT-P0185: nearly parallel vectors can round to a dot product above 1; the result stays finite
TEST(Rotation, fromToNearlyParallelIsFinite)
{
    std::mt19937 gen(1);  // NOLINT
    std::uniform_real_distribution<double> coord(-1.0, 1.0);
    std::uniform_real_distribution<double> nudge(-1e-9, 1e-9);
    for (int i = 0; i < 20000; ++i) {
        Base::Vector3d from(coord(gen), coord(gen), coord(gen));
        Base::Vector3d to(from.x + nudge(gen), from.y, from.z);
        Base::Rotation rot(from, to);
        double q0 {}, q1 {}, q2 {}, q3 {};
        rot.getValue(q0, q1, q2, q3);
        ASSERT_FALSE(std::isnan(q0) || std::isnan(q1) || std::isnan(q2) || std::isnan(q3))
            << "from " << from.x << ' ' << from.y << ' ' << from.z;
    }
}

// GH-34760: isSame with a tolerance below ~1e-14 still tells apart tiny rotations
TEST(Rotation, isSameSmallAngleTolerance)
{
    Base::Rotation identity;
    Base::Rotation tiny(Base::Vector3d(0, 0, 1), 1e-8);
    EXPECT_FALSE(identity.isSame(tiny, 1e-24));
    EXPECT_TRUE(identity.isSame(tiny, 1e-12));
    EXPECT_TRUE(identity.isSame(identity, 0.0));
    Base::Rotation negated(-tiny[0], -tiny[1], -tiny[2], -tiny[3]);
    EXPECT_TRUE(tiny.isSame(negated, 0.0));
}

// GH-21972: a null axis keeps the rotation about the previous axis and is stored raw
TEST(Rotation, nullAxisKeepsRotationRawNull)
{
    Base::Rotation rot(Base::Vector3d(1, 0, 0), 1.0);
    rot.setValue(Base::Vector3d(0, 0, 0), 1.0);
    Base::Vector3d axis;
    double angle {};
    rot.getRawValue(axis, angle);
    EXPECT_TRUE(axis.IsNull());
    rot.getValue(axis, angle);
    EXPECT_TRUE(axis.IsEqual(Base::Vector3d(1, 0, 0), 1e-12));
    EXPECT_TRUE(rot.isSame(Base::Rotation(Base::Vector3d(1, 0, 0), 1.0), 1e-12));
}
