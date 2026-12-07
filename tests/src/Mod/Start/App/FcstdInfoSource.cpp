// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>
#include "src/App/InitApplication.h"

#include <filesystem>
#include <fstream>
#include <string>

#include <QDir>
#include <QTemporaryDir>

#include <App/Application.h>
#include <App/Document.h>
#include <Mod/Start/App/FcstdInfoSource.h>
#include <zipios++/zipoutputstream.h>

#ifndef _WIN32
# include <dirent.h>
#endif

namespace
{
// open file descriptors of this process (-1 where it cannot be counted)
int openFileCount()
{
#ifdef _WIN32
    return -1;
#else
    int count = 0;
    if (DIR* dir = opendir("/dev/fd")) {
        while (readdir(dir)) {
            ++count;
        }
        closedir(dir);
    }
    return count;
#endif
}

// run one info source synchronously and report whether it delivered a result
bool runSource(const QString& path, QByteArray* thumbnail = nullptr)
{
    bool delivered = false;
    auto source = new Start::FcstdInfoSource(path);
    source->setAutoDelete(false);
    QObject::connect(
        source->signals(),
        &Start::FcstdInfoSource::Signals::infoAvailable,
        [&delivered, thumbnail](const QString&, const Start::FileStats&, const QByteArray& image) {
            delivered = true;
            if (thumbnail) {
                *thumbnail = image;
            }
        }
    );
    source->run();
    delete source;
    return delivered;
}
}  // namespace

class FcstdInfoSourceTest: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }

    QString writeFile(const QString& name, const std::string& bytes)
    {
        const QString path = _dir.filePath(name);
        std::ofstream out(std::filesystem::path(path.toStdString()), std::ios::binary);
        out << bytes;
        return path;
    }

    QString savedDocument(const QString& name)
    {
        const QString path = _dir.filePath(name);
        auto doc = App::GetApplication().newDocument("StartInfoSource", "StartInfoSource");
        doc->addObject("App::FeatureTest", "Feature");
        doc->saveAs(path.toUtf8().constData());
        App::GetApplication().closeDocument(doc->getName());
        return path;
    }

    // a project file with the given bytes stored as its thumbnail
    QString projectWithThumbnail(const QString& name, const std::string& thumbnail)
    {
        const QString path = _dir.filePath(name);
        zipios::ZipOutputStream zip(path.toStdString());
        zip.putNextEntry("Document.xml");
        zip << "<?xml version='1.0' encoding='utf-8'?>\n<Document SchemaVersion=\"4\"/>\n";
        zip.putNextEntry("thumbnails/Thumbnail.png");
        zip << thumbnail;
        zip.close();
        return path;
    }

    QTemporaryDir _dir;
};

// GH-32442: a corrupt recent file gets a result without a thumbnail instead of ending FreeCAD
TEST_F(FcstdInfoSourceTest, corruptFilesStillReportInfo)
{
    const QString good = savedDocument(QStringLiteral("good.FCStd"));
    std::ifstream in(std::filesystem::path(good.toStdString()), std::ios::binary);
    const std::string goodBytes {std::istreambuf_iterator<char>(in), {}};
    ASSERT_GT(goodBytes.size(), 200U);

    EXPECT_TRUE(runSource(good));
    EXPECT_TRUE(runSource(writeFile(QStringLiteral("garbage.FCStd"), std::string(4096, 'x'))));
    EXPECT_TRUE(runSource(writeFile(QStringLiteral("empty.FCStd"), std::string())));
    EXPECT_TRUE(runSource(
        writeFile(QStringLiteral("truncated.FCStd"), goodBytes.substr(0, goodBytes.size() / 2))
    ));
    EXPECT_TRUE(runSource(writeFile(QStringLiteral("headonly.FCStd"), goodBytes.substr(0, 40))));
}

// GH-32442: a thumbnail that is not an image is dropped, so the card shows the plain icon
TEST_F(FcstdInfoSourceTest, corruptThumbnailGivesPlainIcon)
{
    QByteArray thumbnail;
    const std::string png("\x89PNG\r\n\x1a\n0000IHDR", 16);
    EXPECT_TRUE(runSource(projectWithThumbnail(QStringLiteral("png.FCStd"), png), &thumbnail));
    EXPECT_FALSE(thumbnail.isEmpty());
    EXPECT_TRUE(
        runSource(projectWithThumbnail(QStringLiteral("junk.FCStd"), std::string(2048, 'j')), &thumbnail)
    );
    EXPECT_TRUE(thumbnail.isEmpty());
}

// GH-32442: reading many recent files leaves no file open behind
TEST_F(FcstdInfoSourceTest, manyFilesLeaveNoOpenFiles)
{
    const QString good = savedDocument(QStringLiteral("many.FCStd"));
    const QString bad = writeFile(QStringLiteral("bad.FCStd"), std::string(4096, 'x'));
    runSource(good);
    const int before = openFileCount();
    for (int i = 0; i < 200; ++i) {
        runSource(i % 2 ? good : bad);
    }
    if (before >= 0) {
        EXPECT_LE(openFileCount(), before + 2);
    }
}
