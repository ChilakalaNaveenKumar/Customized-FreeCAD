// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <QDir>
#include <QString>
#include <QTemporaryDir>

#include <App/Application.h>
#include <src/App/InitApplication.h>

#include <Mod/Material/App/Library.h>

class TestLibrary: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        if (App::Application::GetARGC() == 0) {
            tests::initApplication();
        }
    }
};

// A library named "User" must not claim paths below a folder like "/Users/..."; the library
// here is named like the start of its own root folder to get the same situation anywhere.
TEST_F(TestLibrary, RelativePathKeepsFolderNamesThatStartWithTheLibraryName)  // NOLINT
{
    QTemporaryDir dir;
    ASSERT_TRUE(dir.isValid());
    QString root = QDir(dir.path()).canonicalPath();
    QString first = root.section(QLatin1Char('/'), 1, 1);
    ASSERT_GT(first.length(), 1);
    QString name = first.left(first.length() - 1);

    Materials::Library library(name, root, QString(), false);

    EXPECT_EQ(
        library.getRelativePath(root + QStringLiteral("/Filaments/PLA.FCMat")),
        QStringLiteral("Filaments/PLA.FCMat")
    );
    EXPECT_EQ(
        library.getRelativePath(QStringLiteral("/") + name + QStringLiteral("/Filaments")),
        QStringLiteral("Filaments")
    );
}

TEST_F(TestLibrary, LocalPathKeepsFolderNamesThatStartWithTheLibraryName)  // NOLINT
{
    QTemporaryDir dir;
    ASSERT_TRUE(dir.isValid());
    Materials::Library library(QStringLiteral("Fo"), QDir(dir.path()).canonicalPath(), QString(), false);

    QString base = library.getLocalPath(QStringLiteral(""));
    EXPECT_EQ(library.getLocalPath(QStringLiteral("/Folder")), base + QStringLiteral("/Folder"));
    EXPECT_EQ(library.getLocalPath(QStringLiteral("/Fo/Folder")), base + QStringLiteral("/Folder"));
}
