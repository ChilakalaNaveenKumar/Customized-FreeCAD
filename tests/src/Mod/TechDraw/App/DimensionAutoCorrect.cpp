// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <App/Application.h>
#include <App/Document.h>
#include <Base/Interpreter.h>
#include <Mod/Part/App/FeaturePartBox.h>

#include "Mod/TechDraw/App/DimensionAutoCorrect.h"
#include "Mod/TechDraw/App/DimensionReferences.h"
#include "Mod/TechDraw/App/DrawViewDimension.h"
#include "src/App/InitApplication.h"

class TestDimensionAutoCorrect: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
        Base::Interpreter().loadModule("Part");
        Base::Interpreter().loadModule("TechDraw");
    }

    void SetUp() override
    {
        _docName = App::GetApplication().getUniqueDocumentName("test");
        _doc = App::GetApplication().newDocument(_docName.c_str(), "testUser");
    }

    void TearDown() override
    {
        App::GetApplication().closeDocument(_docName.c_str());
    }

    std::string _docName;
    App::Document* _doc = nullptr;
};

// PIT-P0693: a match in the first cached object is kept, and each saved
// geometry repairs its own reference
TEST_F(TestDimensionAutoCorrect, fixBrokenReferencesKeepsMatchPerReference)
{
    auto* box = _doc->addObject<Part::Box>("Box");
    auto* other = _doc->addObject<Part::Box>("Other");
    other->Placement.setValue(Base::Placement(Base::Vector3d(100, 100, 100), Base::Rotation()));
    _doc->recompute();

    auto* dim = _doc->addObject<TechDraw::DrawViewDimension>("Dimension");
    Part::TopoShape boxShape = box->Shape.getShape();
    Part::TopoShape edge(boxShape.getSubShape("Edge3"));
    Part::TopoShape vertex(boxShape.getSubShape("Vertex5"));
    dim->SavedGeometry.setValues({edge, vertex});

    TechDraw::DimensionAutoCorrect corrector(dim);
    corrector.set3dObjectCache({"Box", "Other"});
    TechDraw::ReferenceVector refs(2);
    EXPECT_TRUE(corrector.fixBrokenReferences(refs));

    ASSERT_EQ(refs.at(0).getObject(), box);
    EXPECT_EQ(refs.at(0).getSubName(), "Edge3");
    ASSERT_EQ(refs.at(1).getObject(), box);
    EXPECT_EQ(refs.at(1).getSubName(), "Vertex5");
}
