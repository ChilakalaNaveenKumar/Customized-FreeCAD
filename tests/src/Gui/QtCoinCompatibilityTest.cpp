// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <QImage>
#include <Inventor/SbImage.h>

#include <Gui/Quarter/QtCoinCompatibility.h>

using SIM::Coin3D::Quarter::QtCoinCompatibility::SbImageToQImage;

// PIT-P0281: 4-channel images keep their alpha, 2-channel images convert at all
TEST(QtCoinCompatibility, rgbaImageKeepsAlpha)
{
    const unsigned char pixel[4] = {10, 20, 30, 0};
    SbImage sbimage(pixel, SbVec2s(1, 1), 4);
    QImage img;
    SbImageToQImage(sbimage, img);
    ASSERT_FALSE(img.isNull());
    EXPECT_TRUE(img.hasAlphaChannel());
    EXPECT_EQ(qAlpha(img.pixel(0, 0)), 0);
}

TEST(QtCoinCompatibility, greyAlphaImageConverts)
{
    const unsigned char pixel[2] = {200, 128};
    SbImage sbimage(pixel, SbVec2s(1, 1), 2);
    QImage img;
    SbImageToQImage(sbimage, img);
    ASSERT_FALSE(img.isNull());
    EXPECT_EQ(qRed(img.pixel(0, 0)), 200);
    EXPECT_EQ(qAlpha(img.pixel(0, 0)), 128);
}
