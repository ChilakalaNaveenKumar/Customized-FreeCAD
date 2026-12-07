// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>
#include <Mod/Mesh/App/Core/Algorithm.h>
#include <Mod/Mesh/App/Core/MeshKernel.h>

// NOLINTBEGIN(cppcoreguidelines-*,readability-*)

namespace
{
// two consistently oriented triangles that share the edge 1-2
MeshCore::MeshKernel makeQuad()
{
    MeshCore::MeshPointArray points;
    points.push_back(MeshCore::MeshPoint(Base::Vector3f(0.0F, 0.0F, 0.0F)));
    points.push_back(MeshCore::MeshPoint(Base::Vector3f(1.0F, 0.0F, 0.0F)));
    points.push_back(MeshCore::MeshPoint(Base::Vector3f(0.0F, 1.0F, 0.0F)));
    points.push_back(MeshCore::MeshPoint(Base::Vector3f(1.0F, 1.0F, 0.0F)));
    MeshCore::MeshFacetArray facets;
    facets.push_back(MeshCore::MeshFacet(0, 1, 2));
    facets.push_back(MeshCore::MeshFacet(1, 3, 2));
    MeshCore::MeshKernel kernel;
    kernel.Adopt(points, facets, true);
    return kernel;
}
}  // namespace

TEST(MeshRefEdgeToFacetsTest, SharedEdgeReportsBothFacetsInEitherDirection)
{
    MeshCore::MeshKernel kernel = makeQuad();
    MeshCore::MeshRefEdgeToFacets ref(kernel);

    auto forward = ref[MeshCore::MeshEdge(1, 2)];
    auto backward = ref[MeshCore::MeshEdge(2, 1)];
    EXPECT_EQ(forward.first, 0U);
    EXPECT_EQ(forward.second, 1U);
    EXPECT_EQ(backward, forward);
}

TEST(MeshRefEdgeToFacetsTest, BoundaryEdgeHasOneFacetAndUnknownEdgeNone)
{
    MeshCore::MeshKernel kernel = makeQuad();
    MeshCore::MeshRefEdgeToFacets ref(kernel);

    auto boundary = ref[MeshCore::MeshEdge(0, 1)];
    EXPECT_EQ(boundary.first, 0U);
    EXPECT_EQ(boundary.second, MeshCore::FACET_INDEX_MAX);

    auto unknown = ref[MeshCore::MeshEdge(0, 3)];
    EXPECT_EQ(unknown.first, MeshCore::FACET_INDEX_MAX);
    EXPECT_EQ(unknown.second, MeshCore::FACET_INDEX_MAX);
}

// NOLINTEND(cppcoreguidelines-*,readability-*)
