// SPDX-License-Identifier: LGPL-2.1-or-later

#include <Mod/Measure/App/SubnameHelper.h>
#include <gtest/gtest.h>

using Measure::SubnameHelper;

TEST(SubnameHelper, pruneLastTermOfEmptyStringIsEmpty)
{
    EXPECT_EQ(SubnameHelper::pruneLastTerm(""), "");
}

TEST(SubnameHelper, pruneLastTermRemovesLastTerm)
{
    EXPECT_EQ(SubnameHelper::pruneLastTerm("A.B.C"), "A.B.");
    EXPECT_EQ(SubnameHelper::pruneLastTerm("A.B.C."), "A.B.");
}

TEST(SubnameHelper, removeGeometryTermStripsElementNames)
{
    EXPECT_EQ(SubnameHelper::removeGeometryTerm("myObj.Vertex1"), "myObj.");
    EXPECT_EQ(SubnameHelper::removeGeometryTerm("a.b.Edge12"), "a.b.");
    EXPECT_EQ(SubnameHelper::removeGeometryTerm("a.Face3"), "a.");
}

TEST(SubnameHelper, removeGeometryTermKeepsObjectsNamedLikeGeometry)
{
    EXPECT_EQ(SubnameHelper::removeGeometryTerm("Body.MyFaceplate"), "Body.MyFaceplate");
    EXPECT_EQ(SubnameHelper::removeGeometryTerm("Body.EdgeBreak"), "Body.EdgeBreak");
    EXPECT_EQ(SubnameHelper::removeGeometryTerm("Body.mySubObj."), "Body.mySubObj.");
}
