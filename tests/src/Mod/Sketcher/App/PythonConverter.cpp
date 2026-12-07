// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <memory>

#include <App/Expression.h>
#include <App/ObjectIdentifier.h>
#include <Mod/Part/App/Geometry.h>
#include <Mod/Sketcher/App/Constraint.h>
#include <Mod/Sketcher/App/GeometryFacade.h>
#include <Mod/Sketcher/App/SketchObject.h>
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

TEST_F(PythonConverterTest, clipboardScriptRoundTripAcceptsEveryGeometryAndConstraintType)
{
    Part::GeomLineSegment line;
    setupLineSegment(line);
    Part::GeomCircle circle;
    setupCircle(circle);
    Part::GeomArcOfCircle arc;
    setupArcOfCircle(arc);
    Part::GeomEllipse ellipse;
    setupEllipse(ellipse);
    Part::GeomArcOfHyperbola hyperbola;
    setupArcOfHyperbola(hyperbola);
    Part::GeomArcOfParabola parabola;
    setupArcOfParabola(parabola);
    Part::GeomPoint point(Base::Vector3d(1, 2, 0));
    Part::GeomBSplineCurve spline(
        {Base::Vector3d(0, 0, 0),
         Base::Vector3d(1, 2, 0),
         Base::Vector3d(3, 2, 0),
         Base::Vector3d(4, 0, 0)},
        {1.0, 1.0, 1.0, 1.0},
        {0.0, 1.0},
        {4, 4},
        3
    );
    Part::GeomLineSegment constructionLine;
    setupLineSegment(constructionLine);
    Sketcher::GeometryFacade::setConstruction(&constructionLine, true);
    std::vector<Part::Geometry*>
        geos {&line, &circle, &arc, &ellipse, &hyperbola, &parabola, &point, &spline, &constructionLine};

    std::vector<std::unique_ptr<Sketcher::Constraint>> owned;
    for (int type = Sketcher::Coincident; type < Sketcher::NumConstraintTypes; ++type) {
        auto c = std::make_unique<Sketcher::Constraint>();
        c->Type = static_cast<Sketcher::ConstraintType>(type);
        c->First = 0;
        c->FirstPos = Sketcher::PointPos::start;
        c->Second = 1;
        c->SecondPos = Sketcher::PointPos::mid;
        c->Third = 2;
        c->ThirdPos = Sketcher::PointPos::end;
        c->setValue(2.5);
        c->Name = "named";
        if (type == Sketcher::InternalAlignment) {
            c->AlignmentType = Sketcher::EllipseMajorDiameter;
        }
        if (type == Sketcher::Text) {
            c->setText("it's a note");
        }
        if (type == Sketcher::Group) {
            c->addElement(Sketcher::GeoElementId(0, Sketcher::PointPos::none));
            c->addElement(Sketcher::GeoElementId(1, Sketcher::PointPos::none));
        }
        owned.push_back(std::move(c));
    }
    std::vector<Sketcher::Constraint*> cstrs;
    for (auto& c : owned) {
        cstrs.push_back(c.get());
    }

    std::string script
        = "# Copied from sketcher. From:\n#objectStr = App.getDocument('a').getObject('b')\n"
        + PythonConverter::convert("objectStr", geos, PythonConverter::Mode::OmitInternalGeometry)
        + PythonConverter::convert("objectStr", cstrs, PythonConverter::GeoIdMode::AddLastGeoIdToGeoIds);

    EXPECT_TRUE(PythonConverter::isSafeClipboardScript(script)) << script;
}

class PythonConverterNamesTest: public SketchObjectTest
{
protected:
    void SetUp() override
    {
        SketchObjectTest::SetUp();
        auto* obj = getObject();
        Part::GeomLineSegment l1;
        l1.setPoints(Base::Vector3d(0, 0, 0), Base::Vector3d(10, 0, 0));
        Part::GeomLineSegment l2;
        l2.setPoints(Base::Vector3d(0, 5, 0), Base::Vector3d(10, 5, 0));
        obj->addGeometry(&l1);
        obj->addGeometry(&l2);
        for (int geo = 0; geo < 2; ++geo) {
            auto* c = new Sketcher::Constraint();
            c->Type = Sketcher::Distance;
            c->First = geo;
            c->setValue(10.0);
            c->Name = geo == 0 ? "Length" : "Width";
            obj->addConstraint(c);
            delete c;
        }
        obj->setExpression(
            obj->Constraints.createPath(1),
            App::Expression::parse(obj, ".Constraints.Length * 2")
        );
    }

    std::string copyScript(const std::vector<int>& ids)
    {
        auto* obj = getObject();
        std::vector<Sketcher::Constraint*> cstrs;
        for (int id : ids) {
            cstrs.push_back(obj->Constraints[id]->copy());
        }
        std::string script = "# Copied from sketcher.\n"
            + PythonConverter::convert("objectStr", cstrs, PythonConverter::GeoIdMode::AddLastGeoIdToGeoIds)
            + PythonConverter::convertConstraintExpressions("objectStr", obj, ids);
        for (auto* c : cstrs) {
            delete c;
        }
        return script;
    }
};

TEST_F(PythonConverterNamesTest, copyCarriesNamesAndExpressionsBetweenCopiedConstraints)
{
    std::string script = copyScript({0, 1});

    EXPECT_NE(
        script.find("objectStr.renameConstraint(lastConstraintId + 0, 'Length')"),
        std::string::npos
    );
    EXPECT_NE(
        script.find("objectStr.renameConstraint(lastConstraintId + 1, 'Width')"),
        std::string::npos
    );
    EXPECT_NE(
        script.find("objectStr.setExpression('.Constraints.Width', '.Constraints.Length * 2')"),
        std::string::npos
    ) << script;
    EXPECT_TRUE(PythonConverter::isSafeClipboardScript(script)) << script;
}

TEST_F(PythonConverterNamesTest, copyDropsExpressionsReferringToConstraintsThatAreNotCopied)
{
    std::string script = copyScript({1});

    EXPECT_NE(script.find("renameConstraint(lastConstraintId + 0, 'Width')"), std::string::npos);
    EXPECT_EQ(script.find("setExpression"), std::string::npos) << script;
}

TEST_F(PythonConverterNamesTest, pasteGivesClashingNamesTheNextFreeSuffix)
{
    std::string script = copyScript({0, 1});

    std::string unique = PythonConverter::makeConstraintNamesUnique(script, {"Length", "Length_1"});

    EXPECT_NE(unique.find("lastConstraintId + 0, 'Length_2')"), std::string::npos) << unique;
    EXPECT_NE(unique.find("'Width')"), std::string::npos);
    EXPECT_NE(
        unique.find("setExpression('.Constraints.Width', '.Constraints.Length_2 * 2')"),
        std::string::npos
    ) << unique;
    EXPECT_TRUE(PythonConverter::isSafeClipboardScript(unique));
    EXPECT_EQ(PythonConverter::makeConstraintNamesUnique(script, {"Other"}), script);
}
