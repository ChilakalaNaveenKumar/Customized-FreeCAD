// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <Base/Color.h>
#include <Mod/Mesh/App/Core/MeshIO.h>
#include <Mod/Mesh/App/Mesh.h>
#include <Mod/Mesh/App/MeshTexture.h>

#include <src/App/InitApplication.h>

// NOLINTBEGIN(cppcoreguidelines-*,readability-*)

namespace
{
MeshCore::MeshPointArray squarePoints()
{
    MeshCore::MeshPointArray points;
    points.push_back(MeshCore::MeshPoint(Base::Vector3f(0.0F, 0.0F, 0.0F)));
    points.push_back(MeshCore::MeshPoint(Base::Vector3f(1.0F, 0.0F, 0.0F)));
    points.push_back(MeshCore::MeshPoint(Base::Vector3f(0.0F, 1.0F, 0.0F)));
    points.push_back(MeshCore::MeshPoint(Base::Vector3f(1.0F, 1.0F, 0.0F)));
    return points;
}

Mesh::MeshObject makeMesh(const std::vector<std::array<int, 3>>& tri)
{
    MeshCore::MeshFacetArray facets;
    for (const auto& t : tri) {
        facets.push_back(MeshCore::MeshFacet(t[0], t[1], t[2]));
    }
    MeshCore::MeshPointArray points = squarePoints();
    MeshCore::MeshKernel kernel;
    kernel.Adopt(points, facets, false);
    return Mesh::MeshObject(kernel);
}
}  // namespace

class MeshTextureTest: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }
};

// a facet that matches two facets of the original mesh gets the default colour
// while the other facets keep theirs
TEST_F(MeshTextureTest, AmbiguousFacetGetsTheDefaultColourWithoutDroppingTheRest)
{
    Mesh::MeshObject reference = makeMesh({{0, 1, 2}, {1, 3, 2}, {0, 1, 2}});
    MeshCore::Material material;
    material.binding = MeshCore::MeshIO::PER_FACE;
    material.diffuseColor = {
        Base::Color(1.0F, 0.0F, 0.0F),
        Base::Color(0.0F, 1.0F, 0.0F),
        Base::Color(0.0F, 0.0F, 1.0F)
    };

    Mesh::MeshTexture texture(reference, material);
    Mesh::MeshObject changed = makeMesh({{1, 3, 2}, {0, 1, 2}});
    MeshCore::Material result;
    Base::Color fallback(0.5F, 0.5F, 0.5F);
    texture.apply(changed, fallback, result);

    ASSERT_EQ(result.binding, MeshCore::MeshIO::PER_FACE);
    ASSERT_EQ(result.diffuseColor.size(), 2U);
    EXPECT_EQ(result.diffuseColor[0], material.diffuseColor[1]);
    EXPECT_EQ(result.diffuseColor[1], fallback);
}

// NOLINTEND(cppcoreguidelines-*,readability-*)
