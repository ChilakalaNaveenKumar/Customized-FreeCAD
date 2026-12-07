// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <filesystem>
#include <iostream>
#include <chrono>
#include <fstream>

#include "Mod/TechDraw/App/LineGroup.h"
#include "src/App/InitApplication.h"

class TestLineGroup: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }
};

TEST_F(TestLineGroup, splitReadsWeights)
{
    auto values = TechDraw::LineGroup::split("*Default,0.35,0.5,0.7,1.4");

    ASSERT_EQ(values.size(), 4U);
    EXPECT_DOUBLE_EQ(values[3], 1.4);
}

// a number too large for a double is a bad cell, not an exception
TEST_F(TestLineGroup, splitToleratesOutOfRangeNumbers)
{
    std::vector<double> values;

    EXPECT_NO_THROW(values = TechDraw::LineGroup::split("*Default,0.35,1e999,0.7,1.4"));
    ASSERT_EQ(values.size(), 4U);
    EXPECT_DOUBLE_EQ(values[1], 0.0);
}

// PIT-P0730: records come from a cached read, which follows the file when it changes
TEST_F(TestLineGroup, recordsFollowTheFile)
{
    auto path = std::filesystem::temp_directory_path() / "td_linegroup_test.csv";
    auto write = [&path](const std::string& text) {
        std::ofstream out(path, std::ios::trunc);
        out << text;
    };

    write("*First,0.1,0.2,0.3,0.4\n*Second,0.5,0.6,0.7,0.8\n");
    EXPECT_EQ(TechDraw::LineGroup::getRecordFromFile(path.string(), 1), "*Second,0.5,0.6,0.7,0.8");
    EXPECT_EQ(TechDraw::LineGroup::getRecordFromFile(path.string(), 0), "*First,0.1,0.2,0.3,0.4");
    EXPECT_TRUE(TechDraw::LineGroup::getRecordFromFile(path.string(), 2).empty());
    EXPECT_TRUE(TechDraw::LineGroup::getRecordFromFile(path.string(), -1).empty());

    write("*Only,1.1,1.2,1.3,1.4 \n");
    EXPECT_EQ(TechDraw::LineGroup::getRecordFromFile(path.string(), 0), "*Only,1.1,1.2,1.3,1.4 ");
    EXPECT_TRUE(TechDraw::LineGroup::getRecordFromFile(path.string(), 1).empty());

    std::filesystem::remove(path);
    EXPECT_TRUE(TechDraw::LineGroup::getRecordFromFile(path.string(), 0).empty());
}

// prints how long repeated lookups take: alternating two files re-reads the file every time,
// which is what every lookup cost before the cache
TEST_F(TestLineGroup, repeatedLookupTime)
{
    auto dir = std::filesystem::temp_directory_path();
    auto fileA = dir / "td_linegroup_time_a.csv";
    auto fileB = dir / "td_linegroup_time_b.csv";
    for (auto* file : {&fileA, &fileB}) {
        std::ofstream out(*file, std::ios::trunc);
        for (int i = 0; i < 60; ++i) {
            out << "*Group" << i << ",0.1,0.2,0.3,0.4\n";
        }
    }
    constexpr int calls = 2000;
    auto timeCalls = [&](bool alternate) {
        auto start = std::chrono::steady_clock::now();
        for (int i = 0; i < calls; ++i) {
            const auto& file = (alternate && i % 2) ? fileB : fileA;
            TechDraw::LineGroup::getRecordFromFile(file.string(), 59);
        }
        return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start)
            .count();
    };
    double reread = timeCalls(true);
    double cached = timeCalls(false);
    std::cout << calls << " lookups in a 60 group file: " << reread << " ms re-reading, " << cached
              << " ms cached\n";
    EXPECT_LT(cached, reread);
    std::filesystem::remove(fileA);
    std::filesystem::remove(fileB);
}
