// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <FCGlobal.h>
#include <App/Application.h>
#include <App/Document.h>
#include <App/SafeMode.h>
#include <Base/CrashReporter/Writer.h>
#define FC_OS_MACOSX 1
#include "App/ProgramOptionsUtilities.h"

#include <src/App/InitApplication.h>
#include <src/TempDirectory.h>

#include <Base/Interpreter.h>

#include <fstream>


using namespace App::Util;

using Spr = std::pair<std::string, std::string>;


class ApplicationTest: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }
};

TEST_F(ApplicationTest, crashReporterInstalled)
{
    EXPECT_FALSE(Base::CrashReporter::Writer::crashReportFilePath().empty());
}

TEST_F(ApplicationTest, fCustomSyntaxLookup)
{
    Spr res {customSyntax("-display")};
    Spr exp {"display", "null"};
    EXPECT_EQ(res, exp);
};
TEST_F(ApplicationTest, fCustomSyntaxMac)
{
    Spr res {customSyntax("-psn_stuff")};
    Spr exp {"psn", "stuff"};
    EXPECT_EQ(res, exp);
};
TEST_F(ApplicationTest, fCustomSyntaxWidgetCount)
{
    Spr res {customSyntax("-widgetcount")};
    Spr exp {"widgetcount", ""};
    EXPECT_EQ(res, exp);
}
TEST_F(ApplicationTest, fCustomSyntaxNotFound)
{
    Spr res {customSyntax("-displayx")};
    Spr exp {"", ""};
    EXPECT_EQ(res, exp);
};
TEST_F(ApplicationTest, fCustomSyntaxAmpersand)
{
    Spr res {customSyntax("@freddie")};
    Spr exp {"response-file", "freddie"};
    EXPECT_EQ(res, exp);
};
TEST_F(ApplicationTest, fCustomSyntaxEmptyIn)
{
    Spr res {customSyntax("")};
    Spr exp {"", ""};
    EXPECT_EQ(res, exp);
};

// PIT-P0126: after Destruct() safe mode is off (the deleted directory pointer was kept)
TEST(SafeMode, DestructTurnsSafeModeOff)
{
    auto& config = App::Application::Config();
    const auto saved = config;
    SafeMode::StartSafeMode();
    EXPECT_TRUE(SafeMode::SafeModeEnabled());
    SafeMode::Destruct();
    EXPECT_FALSE(SafeMode::SafeModeEnabled());
    config = saved;
}

// PIT-P0080: undo()/redo() tell whether a step was undone/redone
TEST_F(ApplicationTest, undoRedoReturnWhetherAStepWasDone)
{
    Base::Interpreter().runString(
        "import FreeCAD\n"
        "_ud = FreeCAD.newDocument('UndoBool')\n"
        "_ud.UndoMode = 1\n"
        "_ur = [_ud.undo(), _ud.redo()]\n"
        "_ud.openTransaction('add')\n"
        "_ud.addObject('App::FeaturePython', 'F')\n"
        "_ud.commitTransaction()\n"
        "_ur += [_ud.UndoCount, _ud.undo(), _ud.UndoCount, _ud.redo(), _ud.redo()]\n"
        "FreeCAD.closeDocument(_ud.Name)\n"
    );
    Base::PyGILStateLocker lock;
    Py::Object result = Base::Interpreter().runStringObject("repr(_ur)");
    EXPECT_EQ(Py::String(result).as_std_string(), "[False, False, 1, True, 0, True, False]");
}

// GH-15966: names are sanitised, so the error for 'my-doc' names 'my_doc'
TEST_F(ApplicationTest, unknownDocumentNameSuggestsSanitisedName)
{
    Base::Interpreter().runString(
        "import FreeCAD\n"
        "_sd = FreeCAD.newDocument('my-doc')\n"
        "_sm = []\n"
        "for _f in (FreeCAD.getDocument, FreeCAD.closeDocument):\n"
        "    try:\n"
        "        _f('my-doc')\n"
        "    except NameError as e:\n"
        "        _sm.append(\"did you mean 'my_doc'\" in str(e))\n"
        "_sm.append(_sd.Name == 'my_doc' and FreeCAD.getDocument('my_doc') is _sd)\n"
        "FreeCAD.closeDocument('my_doc')\n"
        "try:\n"
        "    FreeCAD.getDocument('other-doc')\n"
        "except NameError as e:\n"
        "    _sm.append(str(e) == \"Unknown document 'other-doc'\")\n"
    );
    Base::PyGILStateLocker lock;
    Py::Object result = Base::Interpreter().runStringObject("repr(_sm)");
    EXPECT_EQ(Py::String(result).as_std_string(), "[True, True, True, True]");
}

// GH-31734: a command-line .py runs as __main__, also when its name shadows a stdlib module
TEST_F(ApplicationTest, commandLineScriptRunsAsMain)
{
    tests::TempDirectory dir {"fc_cmdline_py"};
    const auto guard = dir.path() / "guard.py";
    const auto shadow = dir.path() / "this.py";
    std::ofstream(
        guard.string()
    ) << "import builtins\nif __name__ == '__main__':\n    builtins.FC_GUARD_RAN = __file__\n";
    std::ofstream(shadow.string()) << "import builtins\nbuiltins.FC_THIS_RAN = True\n";
    auto processed = App::Application::processFiles({guard.string(), shadow.string()});
    EXPECT_EQ(processed.size(), 2U);
    Base::PyGILStateLocker lock;
    Py::Object result = Base::Interpreter().runStringObject(
        "(getattr(__import__('builtins'), 'FC_GUARD_RAN', '').endswith('guard.py'),"
        " getattr(__import__('builtins'), 'FC_THIS_RAN', False))"
    );
    EXPECT_EQ(Py::String(result.repr()).as_std_string(), "(True, True)");
}

// GH-14862: a new document always announces its label, also when it equals the default
TEST_F(ApplicationTest, newDocumentAnnouncesDefaultLabel)
{
    auto& app = App::GetApplication();
    std::vector<std::string> relabeled;
    auto conn = app.signalRelabelDocument.connect([&](const App::Document& doc) {
        relabeled.emplace_back(doc.Label.getValue());
    });
    App::Document* plain = app.newDocument("RelabelDefault", "Unnamed");
    App::Document* named = app.newDocument("RelabelOther", "Other");
    conn.disconnect();
    EXPECT_EQ(relabeled, (std::vector<std::string> {"Unnamed", "Other"}));
    app.closeDocument(plain->getName());
    app.closeDocument(named->getName());
}

// GH-28683: a document opened by a relative path remembers its absolute file name
TEST_F(ApplicationTest, openDocumentByRelativePathStoresAbsoluteFileName)
{
    auto& app = App::GetApplication();
    tests::TempDirectory dir {"fc_relpath"};
    App::Document* doc = app.newDocument("RelPathBox", "RelPathBox");
    ASSERT_TRUE(doc->saveAs((dir.path() / "relbox.FCStd").string().c_str()));
    app.closeDocument(doc->getName());

    const auto oldCwd = std::filesystem::current_path();
    std::filesystem::current_path(dir.path());
    App::Document* opened = app.openDocument("relbox.FCStd");
    std::filesystem::current_path(oldCwd);
    ASSERT_NE(opened, nullptr);
    EXPECT_TRUE(std::filesystem::path(opened->FileName.getValue()).is_absolute())
        << opened->FileName.getValue();
    app.closeDocument(opened->getName());
}

// GH-11970: directory getters end in exactly one separator and never double one
TEST(ApplicationDirectories, gettersEndInOneSeparator)
{
    tests::initApplication();
    for (const std::string& dir :
         {App::Application::getHomePath(),
          App::Application::getTempPath(),
          App::Application::getUserCachePath(),
          App::Application::getUserAppDataDir(),
          App::Application::getUserMacroDir(),
          App::Application::getResourceDir(),
          App::Application::getLibraryDir(),
          App::Application::getHelpDir()}) {
        ASSERT_GE(dir.size(), 2U) << dir;
        EXPECT_EQ(dir.back(), PATHSEP) << dir;
        EXPECT_NE(dir[dir.size() - 2], PATHSEP) << dir;
        EXPECT_EQ(dir.find(std::string(2, PATHSEP), 1), std::string::npos) << dir;
    }
}
