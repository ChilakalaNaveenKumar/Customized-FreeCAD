// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>
#include <gmock/gmock.h>

#include <cstdio>
#include <filesystem>
#include <fstream>

#include "App/Application.h"
#include "App/Document.h"
#include "App/MergeDocuments.h"
#include "App/PropertyStandard.h"
#include "App/DocumentObject.h"
#include "App/Expression.h"
#include "App/GroupExtension.h"
#include "App/Link.h"
#include "App/PropertyLinks.h"
#include "App/ObjectIdentifier.h"
#include "App/StringHasher.h"
#include "Base/Exception.h"
#include "Base/FileInfo.h"
#include "Base/Stream.h"
#include "Base/Writer.h"
#include <Base/Interpreter.h>
#include <src/App/InitApplication.h>

using ::testing::Eq;
using ::testing::Ne;

// NOLINTBEGIN(readability-magic-numbers)

class FakeWriter: public Base::Writer
{
    void writeFiles() override
    {}
    std::ostream& Stream() override
    {
        return std::cout;
    }
};

class DocumentTest: public ::testing::Test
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

    App::Document* doc()
    {
        return _doc;
    }

private:
    std::string _docName;
    App::Document* _doc {};
};


TEST_F(DocumentTest, addStringHasherIndicatesUnwrittenWhenNew)
{
    // Arrange
    App::StringHasherRef hasher(new App::StringHasher);

    // Act
    auto addResult = doc()->addStringHasher(hasher);

    // Assert
    EXPECT_TRUE(addResult.first);
    EXPECT_THAT(addResult.second, Ne(-1));
}

TEST_F(DocumentTest, addStringHasherIndicatesAlreadyWritten)
{
    // Arrange
    App::StringHasherRef hasher(new App::StringHasher);
    doc()->addStringHasher(hasher);

    // Act
    auto addResult = doc()->addStringHasher(hasher);

    // Assert
    EXPECT_FALSE(addResult.first);
}

TEST_F(DocumentTest, getStringHasherGivesExpectedHasher)
{
    // Arrange
    App::StringHasherRef hasher(new App::StringHasher);
    auto pair = doc()->addStringHasher(hasher);
    int index = pair.second;

    // Act
    auto foundHasher = doc()->getStringHasher(index);

    // Assert
    EXPECT_EQ(hasher, foundHasher);
}

TEST_F(DocumentTest, importObjectsRestoresSourceStringHasher)
{
    // Arrange
    auto& app = App::GetApplication();
    const std::string sourceName = app.getUniqueDocumentName("MergeSource");
    App::Document* source = app.newDocument(sourceName.c_str(), "testUser");
    App::StringHasherRef sourceHasher = source->getStringHasher();
    ASSERT_TRUE(sourceHasher);
    sourceHasher->setSaveAll(true);
    sourceHasher->getID("persisted element name");

    const std::string path = App::Application::getTempFileName();
    ASSERT_TRUE(source->saveAs(path.c_str()));
    const std::string savedPath = source->getFileName();
    app.closeDocument(sourceName.c_str());

    std::size_t restoredStringCount = 0;
    auto connection = doc()->signalFinishImportObjects.connect(
        [this, &restoredStringCount](const std::vector<App::DocumentObject*>&) {
            App::StringHasherRef importedHasher = doc()->getStringHasher(0);
            restoredStringCount = importedHasher ? importedHasher->size() : 0;
        }
    );

    // Act
    std::ifstream stream(savedPath, std::ios::in | std::ios::binary);
    ASSERT_TRUE(stream.is_open());
    App::MergeDocuments merge(doc());
    merge.importObjects(stream);

    // Assert
    EXPECT_GT(restoredStringCount, 0);
    connection.disconnect();
    std::remove(savedPath.c_str());
}

// GH-32285: undo removes a locked property added in the undone step, redo brings it back locked
TEST_F(DocumentTest, undoRemovesLockedPropertyAddedInTheStep)
{
    doc()->openTransaction("create");
    auto obj = doc()->addObject("App::FeaturePython", "Obj");
    doc()->commitTransaction();

    doc()->openTransaction("add locked");
    auto prop = obj->addDynamicProperty("App::PropertyInteger", "Locked", "Group");
    prop->setStatus(App::Property::LockDynamic, true);
    static_cast<App::PropertyInteger*>(prop)->setValue(123);
    doc()->commitTransaction();

    EXPECT_TRUE(doc()->undo());
    EXPECT_EQ(obj->getDynamicPropertyByName("Locked"), nullptr);

    EXPECT_TRUE(doc()->redo());
    auto redone = obj->getDynamicPropertyByName("Locked");
    ASSERT_NE(redone, nullptr);
    EXPECT_TRUE(redone->testStatus(App::Property::LockDynamic));
    EXPECT_EQ(static_cast<App::PropertyInteger*>(redone)->getValue(), 123);
}

// GH-18604: undo restores the group of a dynamic property changed in the undone step
TEST_F(DocumentTest, undoRestoresGroupOfProperty)
{
    doc()->openTransaction("create");
    auto obj = doc()->addObject("App::FeaturePython", "Obj");
    auto prop = obj->addDynamicProperty("App::PropertyInteger", "Value", "Past");
    doc()->commitTransaction();

    doc()->openTransaction("change group");
    Base::PyGILStateLocker lock;
    Py::Object pyObj(obj->getPyObject(), true);
    Py::Callable(pyObj.getAttr("setGroupOfProperty"))
        .apply(Py::TupleN(Py::String("Value"), Py::String("Next")));
    doc()->commitTransaction();
    EXPECT_STREQ(obj->getPropertyGroup(prop), "Next");

    EXPECT_TRUE(doc()->undo());
    ASSERT_NE(obj->getDynamicPropertyByName("Value"), nullptr);
    EXPECT_STREQ(obj->getPropertyGroup(obj->getDynamicPropertyByName("Value")), "Past");
    EXPECT_TRUE(doc()->redo());
    EXPECT_STREQ(obj->getPropertyGroup(obj->getDynamicPropertyByName("Value")), "Next");
}

// GH-32482: a failed saveAs leaves the document name, label and file name unchanged
TEST_F(DocumentTest, failedSaveAsKeepsDocumentUnchanged)
{
    const std::string label = doc()->Label.getValue();
    // a regular file used as a folder: the save cannot create its target
    const auto blocker = std::filesystem::temp_directory_path() / "fc_saveas_blocker";
    std::ofstream(blocker.string()) << "x";
    const std::string bad = (blocker / "doc.FCStd").string();
    bool saved = false;
    try {
        saved = doc()->saveAs(bad.c_str());
    }
    catch (...) {  // NOLINT(bugprone-empty-catch): the failure itself is expected
    }
    EXPECT_FALSE(saved);
    EXPECT_STREQ(doc()->FileName.getValue(), "");
    EXPECT_EQ(std::string(doc()->Label.getValue()), label);
    std::filesystem::remove(blocker);
}

// NOLINTEND(readability-magic-numbers)

// GH-34859: after delete + save + reopen a new object must not reuse the deleted object's id
TEST_F(DocumentTest, objectIdNotReusedAfterReopen)
{
    auto& app = App::GetApplication();
    const std::string name = app.getUniqueDocumentName("IdReuse");
    App::Document* source = app.newDocument(name.c_str(), "testUser");
    source->addObject("App::DocumentObjectGroup", "Kept");
    auto* removed = source->addObject("App::DocumentObjectGroup", "Removed");
    const long removedId = removed->getID();
    source->removeObject("Removed");

    const std::string path = App::Application::getTempFileName() + ".FCStd";
    ASSERT_TRUE(source->saveAs(path.c_str()));
    app.closeDocument(name.c_str());

    App::Document* reopened = app.openDocument(path.c_str());
    ASSERT_NE(reopened, nullptr);
    auto* added = reopened->addObject("App::DocumentObjectGroup", "Added");
    EXPECT_GT(added->getID(), removedId);
    app.closeDocument(reopened->getName());
    std::remove(path.c_str());
}

// GH-33181: restore() of a hidden document must not ask for a view
TEST(DocumentRestore, hiddenDocumentStaysHidden)
{
    tests::initApplication();
    auto& app = App::GetApplication();
    App::DocumentInitFlags flags;
    flags.createView = false;
    flags.temporary = true;
    App::Document* doc = app.newDocument("HiddenRestore", nullptr, flags);
    doc->addObject("App::DocumentObjectGroup", "Group");
    const std::string path = App::Application::getTempFileName() + ".FCStd";
    ASSERT_TRUE(doc->saveCopy(path.c_str()));

    std::vector<bool> createViews;
    auto conn = app.signalNewDocument.connect([&](const App::Document& d, bool createView) {
        if (&d == doc) {
            createViews.push_back(createView);
        }
    });
    doc->restore(path.c_str());
    conn.disconnect();

    EXPECT_EQ(createViews, std::vector<bool> {false});
    EXPECT_TRUE(doc->testStatus(App::Document::TempDoc));
    EXPECT_NE(doc->getObject("Group"), nullptr);
    app.closeDocument(doc->getName());
    std::remove(path.c_str());
}

// GH-8924: save() refuses to overwrite a file changed by someone else; saveAs overwrites
TEST(DocumentSave, refusesFileChangedOnDisk)
{
    tests::initApplication();
    auto& app = App::GetApplication();
    const std::string path = App::Application::getTempFileName() + ".FCStd";
    App::Document* doc = app.newDocument("DiskChanged");
    doc->addObject("App::DocumentObjectGroup", "Group");
    ASSERT_TRUE(doc->saveAs(path.c_str()));
    EXPECT_TRUE(doc->save());
    app.closeDocument(doc->getName());

    doc = app.openDocument(path.c_str());
    ASSERT_NE(doc, nullptr);
    std::ofstream(path, std::ios::app) << "written by another FreeCAD";
    EXPECT_THROW(doc->save(), Base::FileChangedOnDiskException);
    EXPECT_TRUE(doc->saveAs(path.c_str()));
    EXPECT_TRUE(doc->save());
    app.closeDocument(doc->getName());
    std::remove(path.c_str());
}

// GH-6284: merging a project twice makes <<Cube>> follow the second copy's new label
TEST_F(DocumentTest, mergedLabelReferencesFollowRelabel)
{
    auto& app = App::GetApplication();
    const std::string name = app.getUniqueDocumentName("LabelSource");
    App::Document* source = app.newDocument(name.c_str(), "testUser");
    auto* box = source->addObject("App::VarSet", "Box");
    box->Label.setValue("Cube");
    box->addDynamicProperty("App::PropertyFloat", "Width");
    auto* cyl = source->addObject("App::VarSet", "Cylinder");
    cyl->addDynamicProperty("App::PropertyFloat", "Radius");
    cyl->setExpression(
        App::ObjectIdentifier::parse(cyl, "Radius"),
        std::shared_ptr<App::Expression>(App::Expression::parse(cyl, "<<Cube>>.Width"))
    );
    const std::string path = App::Application::getTempFileName() + ".FCStd";
    ASSERT_TRUE(source->saveAs(path.c_str()));
    app.closeDocument(name.c_str());

    for (int i = 0; i < 2; ++i) {
        Base::ifstream str(Base::FileInfo(path), std::ios::in | std::ios::binary);
        App::MergeDocuments merge(doc());
        merge.importObjects(str);
    }
    auto* box2 = doc()->getObject("Box001");
    auto* cyl2 = doc()->getObject("Cylinder001");
    ASSERT_NE(box2, nullptr);
    ASSERT_NE(cyl2, nullptr);
    EXPECT_STREQ(box2->Label.getValue(), "Cube001");
    auto expr = cyl2->getExpression(App::ObjectIdentifier::parse(cyl2, "Radius")).expression;
    ASSERT_TRUE(expr);
    EXPECT_EQ(expr->toString(), "<<Cube001>>.Width");
    std::remove(path.c_str());
}

// GH-32354: dynamic properties of the document take part in undo/redo
TEST_F(DocumentTest, documentPropertyAdditionCanBeUndoneAndRedone)
{
    doc()->openTransaction("Add document property");
    doc()->addDynamicProperty("App::PropertyInteger", "DynamicInteger");
    doc()->commitTransaction();

    ASSERT_NE(doc()->getDynamicPropertyByName("DynamicInteger"), nullptr);
    EXPECT_TRUE(doc()->undo());
    EXPECT_EQ(doc()->getDynamicPropertyByName("DynamicInteger"), nullptr);
    EXPECT_TRUE(doc()->redo());
    EXPECT_NE(doc()->getDynamicPropertyByName("DynamicInteger"), nullptr);
}

TEST_F(DocumentTest, documentPropertyRemovalAndValueCanBeUndone)
{
    auto* prop = freecad_cast<App::PropertyInteger*>(
        doc()->addDynamicProperty("App::PropertyInteger", "DynamicInteger")
    );
    ASSERT_NE(prop, nullptr);
    prop->setValue(1);
    doc()->clearUndos();

    doc()->openTransaction("Change document property");
    prop->setValue(2);
    doc()->commitTransaction();
    EXPECT_TRUE(doc()->undo());
    EXPECT_EQ(prop->getValue(), 1);
    EXPECT_TRUE(doc()->redo());
    EXPECT_EQ(prop->getValue(), 2);

    doc()->openTransaction("Remove document property");
    doc()->removeDynamicProperty("DynamicInteger");
    doc()->commitTransaction();
    ASSERT_EQ(doc()->getDynamicPropertyByName("DynamicInteger"), nullptr);
    EXPECT_TRUE(doc()->undo());
    auto* restored = freecad_cast<App::PropertyInteger*>(
        doc()->getDynamicPropertyByName("DynamicInteger")
    );
    ASSERT_NE(restored, nullptr);
    EXPECT_EQ(restored->getValue(), 2);
    EXPECT_TRUE(doc()->redo());
    EXPECT_EQ(doc()->getDynamicPropertyByName("DynamicInteger"), nullptr);
}

TEST_F(DocumentTest, documentPropertyRenameCanBeUndoneAndRedone)
{
    auto* prop = doc()->addDynamicProperty("App::PropertyInteger", "OriginalName");
    doc()->clearUndos();

    doc()->openTransaction("Rename document property");
    ASSERT_TRUE(doc()->renameDynamicProperty(prop, "NewName"));
    doc()->commitTransaction();

    EXPECT_TRUE(doc()->undo());
    EXPECT_EQ(doc()->getDynamicPropertyByName("NewName"), nullptr);
    EXPECT_EQ(doc()->getDynamicPropertyByName("OriginalName"), prop);
    EXPECT_TRUE(doc()->redo());
    EXPECT_EQ(doc()->getDynamicPropertyByName("NewName"), prop);
}

TEST_F(DocumentTest, documentAndObjectPropertyAdditionsShareTransaction)
{
    auto* obj = doc()->addObject("App::FeaturePython", "Feature");
    doc()->clearUndos();

    doc()->openTransaction("Add properties");
    doc()->addDynamicProperty("App::PropertyBool", "DummyBool", "Base");
    obj->addDynamicProperty("App::PropertyBool", "DummyBool", "Base");
    doc()->commitTransaction();

    EXPECT_TRUE(doc()->undo());
    EXPECT_EQ(doc()->getDynamicPropertyByName("DummyBool"), nullptr);
    EXPECT_EQ(obj->getDynamicPropertyByName("DummyBool"), nullptr);
    EXPECT_TRUE(doc()->redo());
    EXPECT_NE(doc()->getDynamicPropertyByName("DummyBool"), nullptr);
    EXPECT_NE(obj->getDynamicPropertyByName("DummyBool"), nullptr);
    // a locked document property cannot be removed and leaves no undo step
    doc()->clearUndos();
    doc()->getDynamicPropertyByName("DummyBool")->setStatus(App::Property::LockDynamic, true);
    doc()->openTransaction("Remove locked");
    EXPECT_THROW(doc()->removeDynamicProperty("DummyBool"), Base::RuntimeError);
    doc()->commitTransaction();
    EXPECT_EQ(doc()->getAvailableUndos(), 0);
}

// adding an object and aborting the transaction must not touch the destroyed object
TEST_F(DocumentTest, abortedObjectAdditionLeavesNoObject)
{
    doc()->openTransaction("Add");
    doc()->addObject("App::DocumentObjectGroup", "Aborted");
    doc()->abortTransaction();
    EXPECT_EQ(doc()->getObject("Aborted"), nullptr);
}

// GH-18027: the transient directory uses one separator style and no doubled separators
TEST_F(DocumentTest, transientDirIsNormalized)
{
    const std::string dir = doc()->TransientDir.getStrValue();
    ASSERT_FALSE(dir.empty());
    EXPECT_EQ(dir.find("//"), std::string::npos);
    EXPECT_EQ(dir.find("\\\\"), std::string::npos);
#ifdef FC_OS_WIN32
    EXPECT_EQ(dir.find('/'), std::string::npos);
#endif
}

// GH-15563: moving a link into another (saved) document moves only the link
TEST_F(DocumentTest, movingLinkLeavesTargetInPlace)
{
    auto& app = App::GetApplication();
    const std::string base = App::Application::getTempFileName();
    ASSERT_TRUE(doc()->saveAs((base + "_src.FCStd").c_str()));
    const std::string dstName = app.getUniqueDocumentName("MoveDst");
    App::Document* dst = app.newDocument(dstName.c_str(), "testUser");
    ASSERT_TRUE(dst->saveAs((base + "_dst.FCStd").c_str()));

    auto* group = doc()->addObject("App::DocumentObjectGroup", "Group");
    auto* member = doc()->addObject("App::DocumentObjectGroup", "Member");
    group->getExtensionByType<App::GroupExtension>()->addObject(member);
    auto* link = static_cast<App::Link*>(doc()->addObject("App::Link", "Link"));
    link->LinkedObject.setValue(group);

    auto* moved = dst->moveObject(link, true);
    ASSERT_NE(moved, nullptr);
    EXPECT_EQ(doc()->getObject("Group"), group);
    EXPECT_EQ(doc()->getObject("Member"), member);
    EXPECT_EQ(doc()->getObject("Link"), nullptr);
    EXPECT_EQ(dst->getObjects().size(), 1U);
    EXPECT_EQ(static_cast<App::Link*>(moved)->LinkedObject.getValue(), group);
    app.closeDocument(dstName.c_str());
    std::remove((base + "_src.FCStd").c_str());
    std::remove((base + "_dst.FCStd").c_str());
}

// GH-15948: assigning a renamed enumeration list of the same size keeps the chosen index
TEST_F(DocumentTest, renamedEnumerationListKeepsIndex)
{
    EXPECT_NO_THROW(
        Base::Interpreter().runString(
            "import FreeCAD as App\n"
            "o = App.ActiveDocument.addObject('App::FeaturePython', 'EnumHolder')\n"
            "o.addProperty('App::PropertyEnumeration', 'E')\n"
            "o.E = ['a1', 'b1', 'c1']; o.E = 'b1'\n"
            "o.E = ['a2', 'b2', 'c2']\n"
            "assert o.E == 'b2', o.E\n"
            "o.E = ['x', 'b2']\n"
            "assert o.E == 'b2', o.E\n"
        )
    );
}

// GH-32286: the document's map properties are hidden from the property editor
TEST_F(DocumentTest, documentMapPropertiesAreHidden)
{
    EXPECT_TRUE(doc()->getPropertyType(&doc()->Meta) & App::Prop_Hidden);
    EXPECT_TRUE(doc()->getPropertyType(&doc()->Material) & App::Prop_Hidden);
}

// GH-31727: the fine-grained dependency graph shows the coordinate systems as coloured clusters
TEST_F(DocumentTest, fineGrainedGraphShowsCoordinateSystems)
{
    auto hGrp = App::GetApplication().GetParameterGroupByPath(
        "User parameter:BaseApp/Preferences/General"
    );
    bool fineGrained = hGrp->GetBool("FineGrainedRecompute", true);
    hGrp->SetBool("FineGrainedRecompute", true);
    auto* part = doc()->addObject("App::Part", "Part");
    auto* a = doc()->addObject("App::FeaturePython", "A");
    auto* b = doc()->addObject("App::FeaturePython", "B");
    part->getExtensionByType<App::GroupExtension>()->addObjects({a, b});
    static_cast<App::PropertyLink*>(b->addDynamicProperty("App::PropertyLink", "L"))->setValue(a);

    std::stringstream out;
    doc()->exportGraphviz(out);
    hGrp->SetBool("FineGrainedRecompute", fineGrained);
    std::string dot = out.str();
    auto csPos = dot.find("subgraph cluster_cs_Part {");
    ASSERT_NE(csPos, std::string::npos) << dot;
    EXPECT_NE(dot.find("bgcolor=", csPos), std::string::npos);
    EXPECT_GT(dot.find("subgraph cluster_B {"), csPos);
    EXPECT_GT(dot.find("subgraph cluster_A {"), csPos);
}

// GH-9288: a Placement expression that reads the object's own Shape uses the new Shape
TEST_F(DocumentTest, expressionReadingOwnShapeSeesNewShape)
{
    try {
        Base::Interpreter().runString(
            "import FreeCAD, Part\n"
            "class _Box9288:\n"
            "    def execute(self, obj):\n"
            "        pl = obj.Placement\n"
            "        obj.Shape = Part.makeBox(obj.L, 5, 5)\n"
            "        obj.Placement = pl\n"
            "_d = FreeCAD.ActiveDocument\n"
            "_o = _d.addObject('Part::FeaturePython', 'S')\n"
            "_o.addProperty('App::PropertyLength', 'L')\n"
            "_o.L = 10\n"
            "_o.Proxy = _Box9288()\n"
            "_d.recompute()\n"
            "_o.setExpression('.Placement.Base.x', '-.Shape.BoundBox.XLength')\n"
            "_d.recompute()\n"
            "_o.L = 20\n"
            "_d.recompute()\n"
            "_result = abs(_o.Placement.Base.x + 20) < 1e-9 and abs(_o.Shape.BoundBox.XMin + 20) < "
            "1e-9"
            " and 'Touched' not in _o.State\n"
        );
    }
    catch (Base::Exception& e) {
        FAIL() << e.what();
    }
    Base::PyGILStateLocker lock;
    EXPECT_TRUE(Base::Interpreter().runStringObject("_result").isTrue());
}
