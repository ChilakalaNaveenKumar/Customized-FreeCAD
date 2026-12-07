// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <cmath>

#include <BRepBuilderAPI_MakeEdge.hxx>
#include <TopoDS_Edge.hxx>
#include <gp_Pnt.hxx>

#include "src/App/InitApplication.h"

#include <App/Application.h>
#include <App/Document.h>
#include <Mod/Part/App/PartFeature.h>
#include <Mod/PartDesign/App/Body.h>
#include <Mod/PartDesign/App/FeaturePad.h>

// NOLINTBEGIN(readability-magic-numbers,cppcoreguidelines-avoid-magic-numbers)

class ProfileAndPrimitiveTest: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }

    void SetUp() override
    {
        _doc = App::GetApplication().newDocument("ProfileAndPrimitive_test", "testUser");
        _body = _doc->addObject<PartDesign::Body>();
    }

    void TearDown() override
    {
        App::GetApplication().closeDocument(_doc->getName());
    }

    App::Document* getDocument() const
    {
        return _doc;
    }

    PartDesign::Body* getBody() const
    {
        return _body;
    }

private:
    App::Document* _doc = nullptr;
    PartDesign::Body* _body = nullptr;
};

// A straight edge used as profile has no plane: the normal is any direction perpendicular to it
TEST_F(ProfileAndPrimitiveTest, ProfileNormalOfLineIsPerpendicular)
{
    const double directions[][3] = {
        {0.8, 0.6, 0.0},
        {3.0, 1.0, 2.0},
        {-1.0, 4.0, 0.5},
        {0.1, 0.2, 5.0},
        {2.0, -2.0, 2.0},
    };
    for (const auto& d : directions) {
        auto line = getDocument()->addObject<Part::Feature>("Line");
        line->Shape.setValue(BRepBuilderAPI_MakeEdge(gp_Pnt(0, 0, 0), gp_Pnt(d[0], d[1], d[2])).Edge());
        auto pad = getDocument()->addObject<PartDesign::Pad>("Pad");
        pad->Profile.setValue(line, {"Edge1"});

        Base::Vector3d normal = pad->getProfileNormal();

        Base::Vector3d dir(d[0], d[1], d[2]);
        dir.Normalize();
        EXPECT_NEAR(normal * dir, 0.0, 1e-9) << d[0] << " " << d[1] << " " << d[2];
        EXPECT_NEAR(normal.Length(), 1.0, 1e-9);
    }
}
