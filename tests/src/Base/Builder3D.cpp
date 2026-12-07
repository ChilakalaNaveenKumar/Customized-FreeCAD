#include <gtest/gtest.h>

#include <Base/Builder3D.h>
#include <Base/FileInfo.h>

#include <cstdio>
#include <fstream>
#include <sstream>

TEST(Builder3D, openInventor)
{
    Base::Builder3D builder;
    builder.beginSeparator();
    builder.endSeparator();
}

namespace
{
std::string savedText(Base::Builder3D& builder)
{
    const std::string path = Base::FileInfo::getTempFileName() + ".iv";
    builder.saveToFile(path.c_str());
    std::ifstream in(path);
    std::stringstream text;
    text << in.rdbuf();
    in.close();
    std::remove(path.c_str());
    return text.str();
}
}  // namespace

// PIT-P0172: clear() drops what was written, leaving only the header of a fresh builder
TEST(Builder3D, clearDropsContent)
{
    Base::Builder3D fresh;
    Base::Builder3D used;
    used.beginSeparator();
    used.endSeparator();
    used.clear();
    EXPECT_EQ(savedText(used), savedText(fresh));
}
