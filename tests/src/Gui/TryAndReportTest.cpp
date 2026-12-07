// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <stdexcept>
#include <string>
#include <vector>

#include <Base/Console.h>
#include <Base/Exception.h>
#include <Gui/TryAndReport.h>

namespace
{
class ErrorCollector: public Base::ILogger
{
public:
    ErrorCollector()
    {
        Base::Console().attachObserver(this);
    }

    ~ErrorCollector() override
    {
        Base::Console().detachObserver(this);
    }

    const char* name() override
    {
        return "TryAndReportErrorCollector";
    }

    void sendLog(
        const std::string&,
        const std::string& message,
        Base::LogStyle level,
        Base::IntendedRecipient,
        Base::ContentType
    ) override
    {
        if (level == Base::LogStyle::Error) {
            errors.push_back(message);
        }
    }

    std::vector<std::string> errors;
};
}  // namespace

// GH-16905: exceptions are reported where they are thrown, never passed on to Qt
TEST(TryAndReport, returnsTrueWithoutException)
{
    int calls = 0;
    EXPECT_TRUE(Gui::tryAndReport([&] { ++calls; }, "test"));
    EXPECT_EQ(calls, 1);
}

TEST(TryAndReport, reportsEveryExceptionKind)
{
    ErrorCollector collector;
    EXPECT_FALSE(Gui::tryAndReport([] { throw Base::RuntimeError("base error"); }, "slotA"));
    EXPECT_FALSE(Gui::tryAndReport([] { throw std::runtime_error("std error"); }, "slotB"));
    EXPECT_FALSE(Gui::tryAndReport([] { throw 42; }, "slotC"));

    ASSERT_EQ(collector.errors.size(), 3U);
    EXPECT_NE(collector.errors[0].find("slotA"), std::string::npos);
    EXPECT_NE(collector.errors[0].find("base error"), std::string::npos);
    EXPECT_NE(collector.errors[1].find("std error"), std::string::npos);
    EXPECT_NE(collector.errors[2].find("unknown exception caught in slotC"), std::string::npos);
}
