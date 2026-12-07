// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <fstream>
#include <sstream>

#include <Inventor/SoDB.h>
#include <Inventor/SbViewportRegion.h>
#include <Inventor/nodes/SoOrthographicCamera.h>
#include <Inventor/nodes/SoSeparator.h>
#include <Inventor/nodes/SoText2.h>
#include <Base/FileInfo.h>
#include <Gui/SoFCDB.h>
#include <Gui/SoFCVectorizeSVGAction.h>
#include <src/App/InitApplication.h>

// PIT-P0239: text written to an SVG export must be XML-escaped
TEST(SvgVectorize, textIsXmlEscaped)
{
    tests::initApplication();
    SoDB::init();
    if (!Gui::SoFCDB::isInitialized()) {
        Gui::SoFCDB::init();
    }

    auto root = new SoSeparator;
    root->ref();
    root->addChild(new SoOrthographicCamera);
    auto text = new SoText2;
    text->string.setValue("a<b & c");
    root->addChild(text);

    std::string file = Base::FileInfo::getTempFileName() + ".svg";
    {
        Gui::SoFCVectorizeSVGAction action;
        ASSERT_TRUE(action.getOutput()->openFile(file.c_str()));
        action.setOrientation(SoVectorizeAction::PORTRAIT);
        action.beginStandardPage(SoVectorizeAction::A4, 3.0F);
        action.beginViewport();
        action.calibrate(SbViewportRegion(400, 400));
        action.apply(root);
        action.endViewport();
        action.endPage();
        action.getOutput()->closeFile();
    }
    root->unref();

    std::ifstream in(file);
    std::stringstream content;
    content << in.rdbuf();
    Base::FileInfo(file).deleteFile();

    ASSERT_NE(content.str().find("<text"), std::string::npos) << content.str();
    EXPECT_NE(content.str().find("a&lt;b &amp; c"), std::string::npos) << content.str();
    EXPECT_EQ(content.str().find("a<b"), std::string::npos);
}
