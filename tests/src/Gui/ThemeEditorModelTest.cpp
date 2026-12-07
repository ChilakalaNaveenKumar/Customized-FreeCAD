// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <utility>

#include "Gui/Dialogs/DlgThemeEditor.h"
#include "Gui/StyleParameters/ParameterManager.h"

using Gui::StyleParametersModel;
using namespace Gui::StyleParameters;

// PIT-P0265: adding a token announced two rows past the placeholder, and names could be duplicated
class ThemeEditorModel: public ::testing::Test
{
protected:
    ThemeEditorModel()
        : source(
              {{.name = "Alpha", .value = "1"}, {.name = "Beta", .value = "2"}},
              {.name = "User", .options = ParameterSourceOption::UserEditable}
          )
        , model({&source})
    {
        model.reset();
        group = model.index(0, 0, {});
    }

    InMemoryParameterSource source;
    StyleParametersModel model;
    QModelIndex group;
};

TEST_F(ThemeEditorModel, addingATokenInsertsOneRowBeforeThePlaceholder)
{
    ASSERT_EQ(model.rowCount(group), 3);  // two tokens and the add placeholder
    std::pair<int, int> inserted {-1, -1};
    QObject::connect(&model, &QAbstractItemModel::rowsAboutToBeInserted, [&](auto, int first, int last) {
        inserted = {first, last};
    });

    QModelIndex placeholder = model.index(2, StyleParametersModel::ParameterName, group);
    ASSERT_TRUE(model.isAddPlaceholder(placeholder));
    EXPECT_TRUE(model.setData(placeholder, QStringLiteral("Gamma"), Qt::EditRole));
    EXPECT_EQ(inserted, std::make_pair(2, 2));
    EXPECT_EQ(model.rowCount(group), 4);
}

TEST_F(ThemeEditorModel, duplicateNamesAreRejected)
{
    QModelIndex beta = model.index(1, StyleParametersModel::ParameterName, group);
    EXPECT_FALSE(model.setData(beta, QStringLiteral("Alpha"), Qt::EditRole));
    EXPECT_TRUE(model.get("Beta").has_value());

    QModelIndex placeholder = model.index(2, StyleParametersModel::ParameterName, group);
    EXPECT_FALSE(model.setData(placeholder, QStringLiteral("Alpha"), Qt::EditRole));
    EXPECT_EQ(model.rowCount(group), 3);
}
