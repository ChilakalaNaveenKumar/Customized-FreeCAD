// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <QImage>
#include <Inventor/SbMatrix.h>
#include <Inventor/SoDB.h>

#include <Base/Exception.h>
#include <Gui/SoFCOffscreenRenderer.h>

// PIT-P0241: EPS and SGI are both offered, and an unknown extension is reported
TEST(SoFCOffscreenRenderer, offersEpsAndSgi)
{
    SoDB::init();
    const QStringList formats = Gui::SoFCOffscreenRenderer::instance().getWriteImageFiletypeInfo();
    EXPECT_TRUE(formats.contains(QLatin1String("EPS")));
    EXPECT_TRUE(formats.contains(QLatin1String("SGI")) || formats.contains(QLatin1String("RGB")));
}

TEST(SoFCOffscreenRenderer, unknownExtensionThrows)
{
    SoDB::init();
    QImage image(2, 2, QImage::Format_ARGB32);
    image.fill(Qt::white);
    EXPECT_THROW(
        Gui::SoFCOffscreenRenderer::instance()
            .writeToImageFile("not_an_image.xyzunknown", "", SbMatrix::identity(), image),
        Base::FileException
    );
}
