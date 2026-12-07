#include <memory>

#include <gtest/gtest.h>
#include <Mod/CAM/App/Voronoi.h>
#include <Mod/CAM/App/VoronoiCell.h>
#include <Mod/CAM/App/VoronoiEdge.h>
#include <Mod/CAM/App/VoronoiVertex.h>

// NOLINTBEGIN(cppcoreguidelines-*,readability-*)
namespace
{

using Path::Voronoi;

std::unique_ptr<Voronoi> squareDiagram()
{
    auto vd = std::make_unique<Voronoi>();
    const double pts[5][2] = {{0, 0}, {40, 0}, {40, 40}, {0, 40}, {0, 0}};
    for (int i = 0; i < 4; ++i) {
        vd->addSegment(
            Voronoi::segment_type(
                Voronoi::point_type(pts[i][0], pts[i][1]),
                Voronoi::point_type(pts[i + 1][0], pts[i + 1][1])
            )
        );
    }
    vd->construct();
    return vd;
}

// Rebuild the diagram in place from two points: its vectors shrink but keep their storage.
void shrink(Voronoi::diagram_type* dia)
{
    std::vector<Voronoi::point_type> points {Voronoi::point_type(0, 0), Voronoi::point_type(10, 0)};
    std::vector<Voronoi::segment_type> segments;
    dia->clear();
    boost::polygon::construct_voronoi(
        points.begin(),
        points.end(),
        segments.begin(),
        segments.end(),
        static_cast<Voronoi::voronoi_diagram_type*>(dia)
    );
}

}  // namespace

// PIT-P0888: a handle past the end of a rebuilt diagram is unbound, not read from stale storage
TEST(VoronoiTest, edgePastTheEndOfARebuiltDiagramIsUnbound)
{
    auto vd = squareDiagram();
    std::unique_ptr<Path::VoronoiEdge> edge(vd->create<Path::VoronoiEdge>(int(vd->numEdges()) - 1));
    ASSERT_TRUE(edge->isBound());
    shrink(edge->dia);
    ASSERT_LE(edge->dia->edges().size(), size_t(edge->index));
    EXPECT_FALSE(edge->isBound());
}

TEST(VoronoiTest, vertexPastTheEndOfARebuiltDiagramIsUnbound)
{
    auto vd = squareDiagram();
    std::unique_ptr<Path::VoronoiVertex> vertex(
        vd->create<Path::VoronoiVertex>(int(vd->numVertices()) - 1)
    );
    ASSERT_TRUE(vertex->isBound());
    shrink(vertex->dia);
    ASSERT_LE(vertex->dia->vertices().size(), size_t(vertex->index));
    EXPECT_FALSE(vertex->isBound());
}

TEST(VoronoiTest, cellPastTheEndOfARebuiltDiagramIsUnbound)
{
    auto vd = squareDiagram();
    std::unique_ptr<Path::VoronoiCell> cell(vd->create<Path::VoronoiCell>(int(vd->numCells()) - 1));
    ASSERT_TRUE(cell->isBound());
    shrink(cell->dia);
    ASSERT_LE(cell->dia->cells().size(), size_t(cell->index));
    EXPECT_FALSE(cell->isBound());
}
// NOLINTEND(cppcoreguidelines-*,readability-*)
