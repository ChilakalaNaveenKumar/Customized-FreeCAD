// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <App/Application.h>
#include <App/Document.h>
#include <Mod/Spreadsheet/App/Cell.h>
#include <Mod/Spreadsheet/App/Sheet.h>
#include <Mod/Spreadsheet/App/Utils.h>

#include "src/App/InitApplication.h"

class SheetCellTest: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }

    void SetUp() override
    {
        doc = App::GetApplication().newDocument("SheetCellTest", "testUser");
        sheet = freecad_cast<Spreadsheet::Sheet*>(doc->addObject("Spreadsheet::Sheet", "Sheet"));
    }

    void TearDown() override
    {
        App::GetApplication().closeDocument(doc->getName());
    }

    App::Document* doc {};
    Spreadsheet::Sheet* sheet {};
};

// A cell that only carries a style has no property behind it
TEST_F(SheetCellTest, formattedQuantityOfCellWithoutProperty)  // NOLINT
{
    sheet->setAlignment(App::CellAddress("A1"), Spreadsheet::Cell::ALIGNMENT_LEFT);
    auto* cell = sheet->getCell(App::CellAddress("A1"));
    ASSERT_NE(cell, nullptr);
    EXPECT_EQ(cell->getFormattedQuantity(), "");
}

TEST(SpreadsheetUtils, quoteRoundTripKeepsGreaterThan)  // NOLINT
{
    const std::string text = "a>b \"c\" \\ d>";
    EXPECT_EQ(Spreadsheet::unquote(Spreadsheet::quote(text)), text);
}
