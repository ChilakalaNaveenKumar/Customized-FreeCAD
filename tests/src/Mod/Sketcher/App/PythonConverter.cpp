// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <Mod/Part/App/Geometry.h>
#include <Mod/Sketcher/App/Constraint.h>
#include <Mod/Sketcher/App/PythonConverter.h>
#include "SketcherTestHelpers.h"

using namespace SketcherTestHelpers;
using Sketcher::PythonConverter;

class PythonConverterTest: public SketchObjectTest
{
};

TEST_F(PythonConverterTest, clipboardScriptFromConverterIsSafe)
{
    Part::GeomLineSegment line;
    setupLineSegment(line);
    Part::GeomCircle circle;
    setupCircle(circle);
    std::vector<Part::Geometry*> geos {&line, &circle};
    Sketcher::Constraint coincident;
    coincident.Type = Sketcher::Coincident;
    coincident.First = 0;
    coincident.FirstPos = Sketcher::PointPos::start;
    coincident.Second = 1;
    coincident.SecondPos = Sketcher::PointPos::mid;
    Sketcher::Constraint text;
    text.Type = Sketcher::Text;
    text.First = 0;
    text.setText("it's \\ a 'note'");
    std::vector<Sketcher::Constraint*> cstrs {&coincident, &text};

    std::string script
        = "# Copied from sketcher. From:\n#objectStr = App.getDocument('a').getObject('b')\n"
        + PythonConverter::convert("objectStr", geos, PythonConverter::Mode::OmitInternalGeometry)
        + PythonConverter::convert("objectStr", cstrs, PythonConverter::GeoIdMode::AddLastGeoIdToGeoIds);

    EXPECT_TRUE(PythonConverter::isSafeClipboardScript(script));
}

TEST_F(PythonConverterTest, clipboardScriptRejectsArbitraryPython)
{
    EXPECT_FALSE(PythonConverter::isSafeClipboardScript("# Copied from sketcher.\nimport os\n"));
    EXPECT_FALSE(
        PythonConverter::isSafeClipboardScript(
            "# Copied from sketcher.\ngeoList = []\ngeoList.append(__import__('os').system('id'))\n"
        )
    );
    EXPECT_FALSE(
        PythonConverter::isSafeClipboardScript("# Copied from sketcher.\nobjectStr.addConstraint(Sketcher.Constraint('Block', 0)); x = 1\n")
    );
    EXPECT_FALSE(
        PythonConverter::isSafeClipboardScript("# Copied from sketcher.\nobjectStr.addConstraint(Sketcher.Constraint('Text', 0, 'a\\'))\n")
    );
}

TEST_F(PythonConverterTest, exposeInternalGeometryOnlyForGeometryWithInternals)
{
    Part::GeomLineSegment line;
    setupLineSegment(line);
    Part::GeomEllipse ellipse;
    setupEllipse(ellipse);
    std::vector<Part::Geometry*> geos {&line, &ellipse};

    std::string script = PythonConverter::convert("objectStr", geos);

    EXPECT_NE(script.find("objectStr.exposeInternalGeometry(lastGeoId + 1)"), std::string::npos);
    EXPECT_EQ(script.find("exposeInternalGeometry(lastGeoId + 0)"), std::string::npos);
    EXPECT_EQ(script.find("exposeInternalGeometry(lastGeoId + 2)"), std::string::npos);
}
