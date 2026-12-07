#include <memory>

#include <gtest/gtest.h>
#include <Mod/CAM/libarea/AreaOrderer.h>
#include <Mod/CAM/libarea/Curve.h>

// NOLINTBEGIN(cppcoreguidelines-*,readability-*)
namespace
{

std::shared_ptr<heeks::CCurve> square(double x, double y, double size)
{
    auto curve = std::make_shared<heeks::CCurve>();
    curve->append(heeks::CVertex(heeks::Point(x, y)));
    curve->append(heeks::CVertex(heeks::Point(x + size, y)));
    curve->append(heeks::CVertex(heeks::Point(x + size, y + size)));
    curve->append(heeks::CVertex(heeks::Point(x, y + size)));
    curve->append(heeks::CVertex(heeks::Point(x, y)));
    return curve;
}

}  // namespace

// PIT-P1046: nested curves no longer keep their parents alive, so the tree is freed with the orderer
TEST(AreaOrdererTest, curveTreeIsFreedWithTheOrderer)
{
    std::weak_ptr<heeks::CInnerCurves> top;
    {
        heeks::CAreaOrderer orderer;
        orderer.Insert(square(0, 0, 100));
        orderer.Insert(square(10, 10, 50));
        orderer.Insert(square(20, 20, 10));
        top = orderer.m_top_level;
        ASSERT_FALSE(top.expired());
    }
    EXPECT_TRUE(top.expired());
}
// NOLINTEND(cppcoreguidelines-*,readability-*)
