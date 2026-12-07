// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>
#include <Base/XMLTools.h>

#include <atomic>
#include <string>
#include <thread>
#include <vector>

#include <xercesc/util/PlatformUtils.hpp>

class TestXMLTools: public testing::Test
{
};


TEST_F(TestXMLTools, EscapeXmlEmptyString)
{
    EXPECT_EQ(XMLTools::escapeXml(""), "");
}

TEST_F(TestXMLTools, EscapeXmlNoChangesForSafeText)
{
    EXPECT_EQ(XMLTools::escapeXml("abcXYZ_123"), "abcXYZ_123");
    EXPECT_EQ(XMLTools::escapeXml("hello world"), "hello world");
    EXPECT_EQ(XMLTools::escapeXml("line1\nline2\tend"), "line1\nline2\tend");
}

TEST_F(TestXMLTools, EscapeXmlEscapesAmpersand)
{
    EXPECT_EQ(XMLTools::escapeXml("&"), "&amp;");
    EXPECT_EQ(XMLTools::escapeXml("a&b"), "a&amp;b");
}

TEST_F(TestXMLTools, EscapeXmlEscapesLessThanAndGreaterThan)
{
    EXPECT_EQ(XMLTools::escapeXml("<"), "&lt;");
    EXPECT_EQ(XMLTools::escapeXml(">"), "&gt;");
    EXPECT_EQ(XMLTools::escapeXml("a<b"), "a&lt;b");
    EXPECT_EQ(XMLTools::escapeXml("a>b"), "a&gt;b");
    EXPECT_EQ(XMLTools::escapeXml("a<b>c"), "a&lt;b&gt;c");
}

TEST_F(TestXMLTools, EscapeXmlEscapesQuotes)
{
    EXPECT_EQ(XMLTools::escapeXml("\""), "&quot;");
    EXPECT_EQ(XMLTools::escapeXml("'"), "&apos;");
    EXPECT_EQ(XMLTools::escapeXml("a\"b"), "a&quot;b");
    EXPECT_EQ(XMLTools::escapeXml("a'b"), "a&apos;b");
}

TEST_F(TestXMLTools, EscapeXmlEscapesAllFiveInOneString)
{
    // input:  & < > " '
    EXPECT_EQ(XMLTools::escapeXml("&<>\"'"), "&amp;&lt;&gt;&quot;&apos;");
}

TEST_F(TestXMLTools, EscapeXmlDoesNotDoubleEscapeNewlyInsertedEntities)
{
    // This test specifically catches the classic bug where you replace
    // '<' with "&lt;" and then later replace '&' with "&amp;" and end up with "&amp;lt;".
    EXPECT_EQ(XMLTools::escapeXml("<"), "&lt;");
    EXPECT_EQ(XMLTools::escapeXml(">"), "&gt;");
    EXPECT_EQ(XMLTools::escapeXml("\""), "&quot;");
    EXPECT_EQ(XMLTools::escapeXml("'"), "&apos;");
}

TEST_F(TestXMLTools, EscapeXmlComplexMixedContent)
{
    const std::string in = "Tom & Jerry <\"fun\"> 'n' games";
    const std::string out = "Tom &amp; Jerry &lt;&quot;fun&quot;&gt; &apos;n&apos; games";
    EXPECT_EQ(XMLTools::escapeXml(in), out);
}

TEST_F(TestXMLTools, EscapeXmlMultipleAdjacentCharacters)
{
    EXPECT_EQ(XMLTools::escapeXml("&&&&"), "&amp;&amp;&amp;&amp;");
    EXPECT_EQ(XMLTools::escapeXml("<<<<"), "&lt;&lt;&lt;&lt;");
    EXPECT_EQ(XMLTools::escapeXml("\"\"''"), "&quot;&quot;&apos;&apos;");
}

TEST_F(TestXMLTools, EscapeXmlPreservesWhitespaceAndControlCommonInText)
{
    EXPECT_EQ(XMLTools::escapeXml(" a \r\n b \t c "), " a \r\n b \t c ");
}

// PIT-P0142: conversions from several threads must not share output buffers
TEST_F(TestXMLTools, TranscodingFromSeveralThreadsKeepsEachResult)
{
    XERCES_CPP_NAMESPACE::XMLPlatformUtils::Initialize();
    XMLTools::initialize();
    std::atomic<int> wrong {0};
    std::vector<std::thread> threads;
    for (int t = 0; t < 8; ++t) {
        threads.emplace_back([t, &wrong]() {
            const std::string text = std::string(200, static_cast<char>('a' + t)) + "\xC3\xA9";
            for (int i = 0; i < 2000; ++i) {
                auto xml = XMLTools::toXMLString(text.c_str());
                if (XMLTools::toStdString(xml.c_str()) != text) {
                    ++wrong;
                }
            }
        });
    }
    for (auto& thread : threads) {
        thread.join();
    }
    EXPECT_EQ(wrong.load(), 0);
}
