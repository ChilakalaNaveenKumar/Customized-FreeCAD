// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <fstream>

#include <App/Application.h>
#include <App/Document.h>
#include <Base/Exception.h>
#include <Base/FileInfo.h>
#include <Base/Interpreter.h>
#include <Base/Tools.h>
#include <Gui/Application.h>
#include <Gui/SaveConflict.h>
#include <src/App/InitApplication.h>

// GH-8924: Gui::Document saves through Python, so the conflict must still be recognised there
class SaveConflict: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }

    void SetUp() override
    {
        // runs before the suites that leave a Gui::Application, whose save slots need a window
        if (Gui::Application::Instance) {
            GTEST_SKIP() << "a Gui::Application from another suite is alive";
        }
        doc = App::GetApplication().newDocument("SaveConflictDoc", nullptr, {.createView = false});
        file = Base::FileInfo::getTempFileName() + ".FCStd";
        ASSERT_TRUE(doc->saveAs(file.c_str()));
        std::ofstream out(file, std::ios::app | std::ios::binary);
        out << "changed by another program";
    }

    void TearDown() override
    {
        if (!doc) {
            return;
        }
        App::GetApplication().closeDocument(doc->getName());
        Base::FileInfo(file).deleteFile();
    }

    // what Gui::Document::save runs, returning the error it catches
    std::string saveThroughPython(const std::string& command)
    {
        try {
            Base::Interpreter().runString(command.c_str());
        }
        catch (const Base::Exception& e) {
            if (Gui::isChangedOnDiskError(e, doc->FileName.getValue())) {
                return "changed-on-disk";
            }
            return e.what();
        }
        return {};
    }

    App::Document* doc {};
    std::string file;
};

TEST_F(SaveConflict, conflictIsRecognisedAfterPython)
{
    EXPECT_EQ(saveThroughPython("App.getDocument('SaveConflictDoc').save()"), "changed-on-disk");
}

TEST_F(SaveConflict, otherErrorsAreNotAConflict)
{
    EXPECT_FALSE(Gui::isChangedOnDiskError(Base::FileException("no", Base::FileInfo(file)), file));
    Base::FileChangedOnDiskException other {Base::FileInfo(file + ".other")};
    EXPECT_FALSE(Gui::isChangedOnDiskError(Base::RuntimeError(other.what()), file));
    EXPECT_TRUE(Gui::isChangedOnDiskError(other, file));
}

TEST_F(SaveConflict, overwriteSavesToTheSameFile)
{
    std::string escaped = Base::Tools::escapeEncodeFilename(file);
    EXPECT_EQ(saveThroughPython("App.getDocument('SaveConflictDoc').saveAs(u\"" + escaped + "\")"), "");
    EXPECT_EQ(doc->FileName.getStrValue(), file);
    EXPECT_EQ(saveThroughPython("App.getDocument('SaveConflictDoc').save()"), "");
}
