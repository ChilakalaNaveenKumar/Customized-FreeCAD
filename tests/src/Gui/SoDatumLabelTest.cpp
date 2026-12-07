// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <Inventor/SoDB.h>
#include <Inventor/fields/SoField.h>
#include <Gui/SoDatumLabel.h>
#include <Gui/SoFCDB.h>
#include <src/App/InitApplication.h>

// PIT-P0237: param3 (arc start angle) was declared but not a field, SYMMETRIC had no enum name
class SoDatumLabelFields: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
        SoDB::init();
        if (!Gui::SoFCDB::isInitialized()) {
            Gui::SoFCDB::init();
        }
    }
};

TEST_F(SoDatumLabelFields, param3IsARegisteredField)
{
    auto label = new Gui::SoDatumLabel;
    label->ref();
    SoField* field = label->getField(SbName("param3"));
    EXPECT_EQ(field, &label->param3);
    label->unref();
}

TEST_F(SoDatumLabelFields, symmetricHasAnEnumName)
{
    auto label = new Gui::SoDatumLabel;
    label->ref();
    label->datumtype.setValue(SbName("SYMMETRIC"));
    EXPECT_EQ(label->datumtype.getValue(), Gui::SoDatumLabel::SYMMETRIC);
    label->unref();
}
