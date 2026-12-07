// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <memory>

#include <Inventor/nodes/SoNode.h>

#include <Gui/Selection/SoFCSelectionContext.h>

using Gui::SoFCSelectionContext;
using Gui::SoFCSelectionContextBasePtr;

// PIT-P0272: merging must edit the copy it makes, never the shared original context
TEST(SoFCSelectionContext, mergeLeavesTheOriginalContextUntouched)
{
    auto shared = std::make_shared<SoFCSelectionContext>();
    shared->selectionIndex = {1, 2, 3};
    auto input = std::make_shared<SoFCSelectionContext>();
    input->selectionIndex = {2};

    SoFCSelectionContextBasePtr output = shared;
    SoFCSelectionContext::merge(0, output, input, nullptr);

    EXPECT_EQ(shared->selectionIndex, (std::set<int> {1, 2, 3}));
    auto merged = std::dynamic_pointer_cast<SoFCSelectionContext>(output);
    ASSERT_TRUE(merged);
    EXPECT_NE(merged, shared);
    EXPECT_EQ(merged->selectionIndex, (std::set<int> {2}));
}

TEST(SoFCSelectionContext, mergeIntoSelectAllLeavesTheOriginalContextUntouched)
{
    auto shared = std::make_shared<SoFCSelectionContext>();
    shared->selectAll();
    auto input = std::make_shared<SoFCSelectionContext>();
    input->selectionIndex = {4};

    SoFCSelectionContextBasePtr output = shared;
    SoFCSelectionContext::merge(0, output, input, nullptr);

    EXPECT_TRUE(shared->isSelectAll());
    auto merged = std::dynamic_pointer_cast<SoFCSelectionContext>(output);
    ASSERT_TRUE(merged);
    EXPECT_EQ(merged->selectionIndex, (std::set<int> {4}));
}
