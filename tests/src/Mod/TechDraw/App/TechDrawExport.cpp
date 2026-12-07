// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <BRepBuilderAPI_MakeEdge.hxx>
#include <Geom_Parabola.hxx>
#include <gp_Ax2.hxx>
#include <gp_Parab.hxx>

#include "Mod/TechDraw/App/TechDrawExport.h"
#include "src/App/InitApplication.h"

class TestTechDrawExport: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }

    static size_t count(const std::string& text, const std::string& token)
    {
        size_t found = 0;
        for (size_t pos = text.find(token); pos != std::string::npos;
             pos = text.find(token, pos + token.size())) {
            ++found;
        }
        return found;
    }
};

// a parabola has no DXF entity of its own, so it must follow the curve, not the chord
TEST_F(TestTechDrawExport, dxfCurveWithoutEntityIsTessellated)
{
    Handle(Geom_Parabola) parabola = new Geom_Parabola(gp_Parab(gp_Ax2(), 10.0));
    TopoDS_Edge edge = BRepBuilderAPI_MakeEdge(parabola, -20.0, 20.0).Edge();

    TechDraw::DXFOutput dxf;
    std::string text = dxf.exportEdges(edge);

    EXPECT_GT(count(text, "AcDbLine"), 2U);
}
