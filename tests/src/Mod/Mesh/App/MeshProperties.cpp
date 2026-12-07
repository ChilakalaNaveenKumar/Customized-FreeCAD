// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <cmath>
#include <vector>

#include <Base/Matrix.h>
#include <Base/Vector3D.h>
#include <Mod/Mesh/App/MeshProperties.h>

// NOLINTBEGIN(cppcoreguidelines-*,readability-*)

TEST(MeshPropertyNormalList, NonUniformScaleUsesTheInverseTranspose)
{
    Mesh::PropertyNormalList prop;
    const float h = std::sqrt(0.5F);
    prop.setValues(std::vector<Base::Vector3f> {Base::Vector3f(h, h, 0.0F)});

    Base::Matrix4D mat;
    mat.scale(2.0, 1.0, 1.0);
    prop.transformGeometry(mat);

    // the normal of a plane stretched along x leans towards y: (1/2, 1, 0) normalised
    const float len = std::sqrt(0.25F + 1.0F);
    EXPECT_NEAR(prop[0].x, 0.5F / len, 1e-5F);
    EXPECT_NEAR(prop[0].y, 1.0F / len, 1e-5F);
    EXPECT_NEAR(prop[0].z, 0.0F, 1e-5F);
}

TEST(MeshPropertyNormalList, ZeroScaleKeepsTheNormals)
{
    Mesh::PropertyNormalList prop;
    prop.setValues(std::vector<Base::Vector3f> {Base::Vector3f(0.0F, 0.0F, 1.0F)});

    Base::Matrix4D mat;
    mat.scale(0.0, 1.0, 1.0);
    prop.transformGeometry(mat);

    EXPECT_FALSE(std::isnan(prop[0].x));
    EXPECT_FALSE(std::isnan(prop[0].y));
    EXPECT_FALSE(std::isnan(prop[0].z));
}

TEST(MeshPropertyNormalList, RotationStillRotates)
{
    Mesh::PropertyNormalList prop;
    prop.setValues(std::vector<Base::Vector3f> {Base::Vector3f(1.0F, 0.0F, 0.0F)});

    Base::Matrix4D mat;
    mat.rotZ(1.5707963267948966);
    prop.transformGeometry(mat);

    EXPECT_NEAR(prop[0].x, 0.0F, 1e-5F);
    EXPECT_NEAR(prop[0].y, 1.0F, 1e-5F);
}

// NOLINTEND(cppcoreguidelines-*,readability-*)
