// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <QDir>

#include "Gui/Dialogs/DlgProjectUtility.h"

using Gui::Dialog::DlgProjectUtility;

// GH-9714: Create named every archive project.fcstd
TEST(ProjectUtility, archiveIsNamedAfterTheExtractedFolder)
{
    QString dest = QDir::tempPath();
    EXPECT_EQ(
        DlgProjectUtility::archivePath(QStringLiteral("/work/Gearbox/Document.xml"), dest),
        QDir(dest).absoluteFilePath(QStringLiteral("Gearbox.FCStd"))
    );
}

TEST(ProjectUtility, rootFolderFallsBackToProject)
{
    QString dest = QDir::tempPath();
    EXPECT_EQ(
        DlgProjectUtility::archivePath(QStringLiteral("/Document.xml"), dest),
        QDir(dest).absoluteFilePath(QStringLiteral("project.FCStd"))
    );
}
