// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <filesystem>

#include <QDir>

#include <App/Metadata.h>
#include <Gui/PreferencePackManager.h>
#include <src/App/InitApplication.h>

// PIT-P0224: re-creating a pack (every rescan does) must not grow the global search paths
TEST(PreferencePack, searchPathsAreAddedOnce)
{
    tests::initApplication();
    const auto dir = std::filesystem::temp_directory_path();
    App::Metadata metadata;
    Gui::PreferencePack first(dir, metadata);
    const auto qssCount = QDir::searchPaths(QStringLiteral("qss")).size();
    const auto overlayCount = QDir::searchPaths(QStringLiteral("overlay")).size();
    Gui::PreferencePack second(dir, metadata);
    EXPECT_EQ(QDir::searchPaths(QStringLiteral("qss")).size(), qssCount);
    EXPECT_EQ(QDir::searchPaths(QStringLiteral("overlay")).size(), overlayCount);
}
