// SPDX-License-Identifier: LGPL-2.1-or-later

#include "gtest/gtest.h"
#include <gmock/gmock.h>

#include <src/App/InitApplication.h>

#include <App/Application.h>
#include <App/Document.h>
#include <App/DocumentObject.h>
#include <App/GeoFeatureGroupExtension.h>
#include <App/GroupExtension.h>
#include <App/OriginGroupExtension.h>
#include <algorithm>
#include <set>
#include <App/PropertyLinks.h>
#include <Base/Interpreter.h>

using namespace App;

// NOLINTBEGIN(readability-magic-numbers,cppcoreguidelines-avoid-magic-numbers)

class DocumentObjectTest: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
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

    // NOLINTBEGIN(cppcoreguidelines-non-private-member-variables-in-classes)
    std::string _docName {};
    App::Document* _doc {};
    // NOLINTEND(cppcoreguidelines-non-private-member-variables-in-classes)
};


TEST_F(DocumentObjectTest, getSubObjectList)
{
    // Arrange

    // The name of a Part::Box added to the document
    auto boxName {_doc->addObject("Part::Box")->getNameInDocument()};
    // The name of a Part::Cylinder added to the document
    auto cylName {_doc->addObject("Part::Cylinder")->getNameInDocument()};
    // An App::Part object added to the document
    auto part {_doc->addObject("App::Part")};
    // The name of the App::Part added to the document
    auto partName {part->getNameInDocument()};
    // The name of the object used as argument for the calls of DocumentObject::getSubObjectList()
    auto subName {std::string()};

    // A vector of int used as argument for the call of DocumentObject::getSubObjectList() with
    // argument flatten not set (or set to false)
    auto sizesNoFlatten {std::vector<int>()};
    // A vector of int used as argument for the call of DocumentObject::getSubObjectList() with
    // argument flatten set to true
    auto sizesFlatten {std::vector<int>()};
    // A helper string used to compose the argument of some calls of
    // Base::Interpreter().runString()
    auto cmd {std::string()};

    // Performing a fusion to create an object that will be searched with the calls of
    // DocumentObject::getSubObjectList()
    Base::Interpreter().runString("from BOPTools import BOPFeatures");
    Base::Interpreter().runString("bp = BOPFeatures.BOPFeatures(App.activeDocument())");
    cmd = "bp.make_multi_fuse([\"";
    cmd += boxName;
    cmd += "\", \"";
    cmd += cylName;
    cmd += "\", ])";
    Base::Interpreter().runString(cmd.c_str());
    Base::Interpreter().runString("App.ActiveDocument.recompute()");
    // The name of the fusion object
    auto fuseName {_doc->getObject("Fusion")->getNameInDocument()};

    // Defining the name of the object that will be searched with the calls of
    // DocumentObject::getSubObjectList()
    subName = fuseName;
    subName += ".";
    subName += boxName;
    subName += ".Edge1";

    // Adding the fusion to the App::Part object to test the differences between calling
    // DocumentObject::getSubObjectList() with the flatten argument set to false or set to true
    cmd = "App.ActiveDocument.getObject(\"";
    cmd += partName;
    cmd += "\").addObject(App.ActiveDocument.getObject(\"";
    cmd += fuseName;
    cmd += "\"))";
    Base::Interpreter().runString(cmd.c_str());
    Base::Interpreter().runString("App.ActiveDocument.recompute()");

    // A vector of DocumentObjects used to store the result of the call to
    // DocumentObject::getSubObjectList() without the subname parameter
    auto docSubObjsNoSubName {std::vector<DocumentObject*>()};
    // A vector of DocumentObjects used to store the result of the call to
    // DocumentObject::getSubObjectList() with only the subname parameter
    auto docSubObjsWithSubName {std::vector<DocumentObject*>()};
    // A vector of DocumentObjects used to store the result of the call to
    // DocumentObject::getSubObjectList() with the parameters subname and subsizes
    auto docSubObjsWithSubSizes {std::vector<DocumentObject*>()};
    // A vector of DocumentObjects used to store the result of the call to
    // DocumentObject::getSubObjectList() with the flatten parameter set to true
    auto docSubObjsFlatten {std::vector<DocumentObject*>()};

    // Act
    docSubObjsNoSubName = part->getSubObjectList(nullptr);
    docSubObjsWithSubName = part->getSubObjectList(subName.c_str());
    docSubObjsWithSubSizes = part->getSubObjectList(subName.c_str(), &sizesNoFlatten);
    docSubObjsFlatten = part->getSubObjectList(subName.c_str(), &sizesFlatten, true);

    // Assert

    // If DocumentObject::getSubObjectList() is called without giving the subname argument it
    // returns a vector with only one entry, corresponding to the object that called the method
    EXPECT_EQ(docSubObjsNoSubName.size(), 1);
    EXPECT_EQ(docSubObjsNoSubName[0]->getID(), _doc->getObject(partName)->getID());

    // If DocumentObject::getSubObjectList() is called with the subname argument it returns a vector
    // with one entry for each sub object in the subname plus one entry with the object that called
    // the method
    EXPECT_EQ(docSubObjsWithSubName.size(), 3);
    EXPECT_EQ(docSubObjsWithSubName[0]->getID(), _doc->getObject(partName)->getID());
    EXPECT_EQ(docSubObjsWithSubName[1]->getID(), _doc->getObject(fuseName)->getID());
    EXPECT_EQ(docSubObjsWithSubName[2]->getID(), _doc->getObject(boxName)->getID());

    // If DocumentObject::getSubObjectList() is called with the subsizes argument it returns the
    // same vector of the previous case and the subsizes argument stores the positions in the
    // subname string corresponding to start of the sub objects names.
    // The position takes into account also the '.' in the subname
    EXPECT_EQ(docSubObjsWithSubSizes.size(), 3);
    EXPECT_EQ(docSubObjsWithSubSizes[0]->getID(), _doc->getObject(partName)->getID());
    EXPECT_EQ(docSubObjsWithSubSizes[1]->getID(), _doc->getObject(fuseName)->getID());
    EXPECT_EQ(docSubObjsWithSubSizes[2]->getID(), _doc->getObject(boxName)->getID());
    EXPECT_EQ(sizesNoFlatten.size(), 3);
    EXPECT_EQ(sizesNoFlatten[0], 0);
    EXPECT_EQ(sizesNoFlatten[1], strlen(fuseName) + 1);
    EXPECT_EQ(sizesNoFlatten[2], strlen(fuseName) + strlen(boxName) + 2);

    // If DocumentObject::getSubObjectList() is called with the flattened argument set to true, it
    // returns a vector with all the sub objects in the subname that don't belong to the same
    // App::GeoFeatureGroupExtension object, plus one entry with the object that called the method
    EXPECT_EQ(docSubObjsFlatten.size(), 2);
    EXPECT_EQ(docSubObjsFlatten[0]->getID(), _doc->getObject(partName)->getID());
    EXPECT_EQ(docSubObjsFlatten[1]->getID(), _doc->getObject(boxName)->getID());
    EXPECT_EQ(sizesFlatten.size(), 2);
    EXPECT_EQ(sizesFlatten[0], 0);
    EXPECT_EQ(sizesFlatten[1], strlen(fuseName) + strlen(boxName) + 2);
}

// GH-19600: getFirstParent returns the group that holds the object, whatever the in-list order
TEST_F(DocumentObjectTest, firstParentIsTheDirectGroup)
{
    auto part = _doc->addObject("App::Part");
    auto group = _doc->addObject("App::DocumentObjectGroup");
    auto obj = _doc->addObject("App::FeaturePython");
    auto partGroup = part->getExtensionByType<GroupExtension>();
    auto groupGroup = group->getExtensionByType<GroupExtension>();
    partGroup->addObject(group);
    groupGroup->addObject(obj);
    EXPECT_EQ(obj->getFirstParent(), group);

    // moving the group out and back reorders the in-list of obj
    partGroup->removeObject(group);
    partGroup->addObject(group);
    EXPECT_EQ(obj->getFirstParent(), group);
    EXPECT_EQ(group->getFirstParent(), part);
}

// GH-33551: an object whose only holders are links or a plain group is also shown at the root
TEST_F(DocumentObjectTest, parentsIncludeRootWhenOnlyLinksHoldIt)
{
    auto box = _doc->addObject("App::FeaturePython", "Box");
    auto part = _doc->addObject("App::Part", "Part");
    auto link = _doc->addObject("App::Link", "Link");
    static_cast<App::PropertyLink*>(link->getPropertyByName("LinkedObject"))->setValue(box);
    part->getExtensionByType<GroupExtension>()->addObject(link);
    auto outer = _doc->addObject("App::Part", "Outer");
    outer->getExtensionByType<GroupExtension>()->addObject(part);
    auto group = _doc->addObject("App::DocumentObjectGroup", "Group");
    group->getExtensionByType<GroupExtension>()->addObject(outer);
    auto groupLink = _doc->addObject("App::Link", "GroupLink");
    static_cast<App::PropertyLink*>(groupLink->getPropertyByName("LinkedObject"))->setValue(group);
    _doc->recompute();

    std::set<std::string> paths;
    for (auto& [root, sub] : link->getParents()) {
        paths.insert(std::string(root->getNameInDocument()) + ":" + sub);
    }
    EXPECT_THAT(paths, ::testing::Contains("Outer:Part.Link."));
    EXPECT_THAT(paths, ::testing::Contains("GroupLink:Outer.Part.Link."));
}

// GH-30501: moving a sketch from a Body to a parent part leaves the features that use it in the
// Body; between plain parts the dependents still move along
TEST_F(DocumentObjectTest, movingOutOfBodyKeepsBodyFeatures)
{
    try {
        Base::Interpreter().runString(
            "import FreeCAD, Part, PartDesign, Sketcher\n"
            "_d = FreeCAD.ActiveDocument\n"
            "_p1 = _d.addObject('App::Part', 'P1')\n"
            "_p2 = _d.addObject('App::Part', 'P2')\n"
            "_p1.addObject(_p2)\n"
            "_b = _d.addObject('PartDesign::Body', 'Body')\n"
            "_p2.addObject(_b)\n"
            "def _rect(sk, a, b):\n"
            "    v = [FreeCAD.Vector(a, a, 0), FreeCAD.Vector(b, a, 0), FreeCAD.Vector(b, b, 0),"
            " FreeCAD.Vector(a, b, 0)]\n"
            "    for i in range(4):\n"
            "        sk.addGeometry(Part.LineSegment(v[i], v[(i + 1) % 4]))\n"
            "_ref = _b.newObject('Sketcher::SketchObject', 'Ref')\n"
            "_rect(_ref, 2, 4)\n"
            "_s1 = _b.newObject('Sketcher::SketchObject', 'S1')\n"
            "_rect(_s1, 0, 10)\n"
            "_pad = _b.newObject('PartDesign::Pad', 'Pad')\n"
            "_pad.Profile = _s1\n"
            "_d.recompute()\n"
            "_s2 = _b.newObject('Sketcher::SketchObject', 'S2')\n"
            "_s2.addExternal('Ref', 'Edge1')\n"
            "_pocket = _b.newObject('PartDesign::Pocket', 'Pocket')\n"
            "_pocket.Profile = _s2\n"
            "_d.recompute()\n"
            "_p1.addObject(_ref)\n"
            "_result = [o.Name for o in _b.Group] == ['S1', 'Pad', 'S2', 'Pocket']"
            " and _p1.hasObject(_ref, False)\n"
        );
    }
    catch (Base::Exception& e) {
        FAIL() << e.what();
    }
    Base::PyGILStateLocker lock;
    EXPECT_TRUE(Base::Interpreter().runStringObject("_result").isTrue());
}

// GH-26099: an object dropped into a part leaves the objects it links to in their own group
TEST_F(DocumentObjectTest, addingToPartKeepsLinkedObjectsInTheirGroups)
{
    auto part = _doc->addObject("App::Part", "Part");
    auto inner = _doc->addObject("App::Part", "Inner");
    auto other = _doc->addObject("App::Part", "Other");
    auto partGroup = part->getExtensionByType<GroupExtension>();
    auto innerGroup = inner->getExtensionByType<GroupExtension>();
    auto otherGroup = other->getExtensionByType<GroupExtension>();
    partGroup->addObject(inner);
    auto linkTo = [this](const char* name, DocumentObject* source) {
        auto obj = _doc->addObject("App::FeaturePython", name);
        auto prop = obj->addDynamicProperty("App::PropertyLink", "Source");
        static_cast<App::PropertyLink*>(prop)->setValue(source);
        return obj;
    };
    auto inInner = _doc->addObject("App::FeaturePython", "InInner");
    innerGroup->addObject(inInner);
    auto inOther = _doc->addObject("App::FeaturePython", "InOther");
    otherGroup->addObject(inOther);
    auto atRoot = _doc->addObject("App::FeaturePython", "AtRoot");
    auto mirrorInner = linkTo("MirrorInner", inInner);
    auto mirrorOther = linkTo("MirrorOther", inOther);
    auto mirrorRoot = linkTo("MirrorRoot", atRoot);

    partGroup->addObjects({mirrorInner, mirrorOther, mirrorRoot});

    EXPECT_EQ(innerGroup->Group.getValues(), std::vector<DocumentObject*> {inInner});
    EXPECT_EQ(otherGroup->Group.getValues(), std::vector<DocumentObject*> {inOther});
    EXPECT_EQ(
        partGroup->Group.getValues(),
        (std::vector<DocumentObject*> {inner, mirrorInner, mirrorOther, atRoot, mirrorRoot})
    );
}

// GH-31091: an object that refers to something inside a part through the part itself can be added
// to that part: the reference is shortened instead of leaving a dependency loop
TEST_F(DocumentObjectTest, addingToPartShortensLinksThroughThePart)
{
    auto outer = _doc->addObject("App::Part", "Outer");
    auto inner = _doc->addObject("App::Part", "Inner");
    auto target = _doc->addObject("App::FeaturePython", "Target");
    outer->getExtensionByType<GroupExtension>()->addObject(inner);
    inner->getExtensionByType<GroupExtension>()->addObject(target);
    auto obj = _doc->addObject("App::FeaturePython", "Obj");
    auto prop = static_cast<App::PropertyLinkSub*>(
        obj->addDynamicProperty("App::PropertyLinkSub", "Support")
    );
    prop->setValue(outer, {"Inner.Target."});

    outer->getExtensionByType<GroupExtension>()->addObject(obj);

    EXPECT_EQ(prop->getValue(), inner);
    EXPECT_EQ(prop->getSubValues(), std::vector<std::string> {"Target."});
    EXPECT_FALSE(outer->getInListEx(true).contains(obj));
    EXPECT_TRUE(outer->getExtensionByType<GroupExtension>()->hasObject(obj));
}

// GH-30941: the Label tooltips do not show the string encoding
TEST_F(DocumentObjectTest, labelDocumentationHasNoEncoding)
{
    auto obj = _doc->addObject("App::FeaturePython", "Obj");
    EXPECT_STREQ(obj->Label.getDocumentation(), "User name of the object");
    EXPECT_STREQ(obj->Label2.getDocumentation(), "User description of the object");
}

// GH-26351: removing a copied origin that lists the original datums keeps the original ones
TEST_F(DocumentObjectTest, removingCopiedOriginKeepsSharedDatums)
{
    auto part = _doc->addObject("App::Part");
    auto origin = part->getExtensionByType<OriginGroupExtension>()->Origin.getValue();
    ASSERT_NE(origin, nullptr);
    auto features = static_cast<App::PropertyLinkList*>(origin->getPropertyByName("OriginFeatures"))
                        ->getValues();
    auto copies = _doc->copyObject({origin}, false);
    ASSERT_EQ(copies.size(), 1U);

    _doc->removeObject(copies[0]->getNameInDocument());
    for (auto feature : features) {
        EXPECT_TRUE(feature->isAttachedToDocument());
    }
}

// NOLINTEND(readability-magic-numbers, cppcoreguidelines-avoid-magic-numbers)

// GH-18687: the named property list (used by the expression completer) includes extension properties
TEST_F(DocumentObjectTest, namedPropertyListIncludesExtensionProperties)
{
    auto* part = _doc->addObject("App::Part", "Part");
    std::vector<std::pair<const char*, App::Property*>> list;
    part->getPropertyNamedList(list);
    auto has = [&list](const char* name, App::Property* prop) {
        return std::ranges::any_of(list, [&](const auto& entry) {
            return std::string(entry.first) == name && entry.second == prop;
        });
    };
    EXPECT_TRUE(has("Group", part->getPropertyByName("Group")));
    EXPECT_TRUE(has("Origin", part->getPropertyByName("Origin")));
    EXPECT_TRUE(has("Placement", part->getPropertyByName("Placement")));
    std::vector<App::Property*> plain;
    part->getPropertyList(plain);
    EXPECT_EQ(list.size(), plain.size());
}
