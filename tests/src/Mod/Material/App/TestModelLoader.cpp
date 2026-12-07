// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <list>
#include <map>
#include <memory>

#include <QDir>
#include <QFile>
#include <QString>
#include <QTemporaryDir>
#include <QTextStream>

#include <App/Application.h>
#include <src/App/InitApplication.h>

#include <Mod/Material/App/Model.h>
#include <Mod/Material/App/ModelLoader.h>

class TestModelLoader: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        if (App::Application::GetARGC() == 0) {
            tests::initApplication();
        }
    }
};

// A model that inherits from a UUID which is not loaded must not crash the loader
TEST_F(TestModelLoader, MissingInheritedModel)  // NOLINT
{
    QTemporaryDir dir;
    ASSERT_TRUE(dir.isValid());
    QFile file(QDir(dir.path()).filePath(QStringLiteral("Orphan.yml")));
    ASSERT_TRUE(file.open(QIODevice::WriteOnly | QIODevice::Text));
    QTextStream(&file) << "Model:\n"
                       << "  Name: \"Orphan\"\n"
                       << "  UUID: '5e4f0a2c-3c3a-4a0e-9d4b-0f0f0f0f0f01'\n"
                       << "  URL: ''\n"
                       << "  Description: \"inherits a model that does not exist\"\n"
                       << "  DOI: \"\"\n"
                       << "  Inherits:\n"
                       << "    - Missing:\n"
                       << "      UUID: '5e4f0a2c-3c3a-4a0e-9d4b-0f0f0f0f0f99'\n"
                       << "  Thing:\n"
                       << "    DisplayName: \"Thing\"\n"
                       << "    Type: 'Float'\n"
                       << "    Units: ''\n"
                       << "    URL: ''\n"
                       << "    Description: \"a thing\"\n";
    file.close();

    auto modelMap = std::make_shared<std::map<QString, std::shared_ptr<Materials::Model>>>();
    auto libraries = std::make_shared<std::list<std::shared_ptr<Materials::ModelLibrary>>>();
    libraries->push_back(
        std::make_shared<Materials::ModelLibraryLocal>(
            QStringLiteral("OrphanTest"),
            dir.path(),
            QString(),
            true
        )
    );

    EXPECT_NO_THROW(Materials::ModelLoader(modelMap, libraries));
    EXPECT_TRUE(modelMap->contains(QStringLiteral("5e4f0a2c-3c3a-4a0e-9d4b-0f0f0f0f0f01")));
}
