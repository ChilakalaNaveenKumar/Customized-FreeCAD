// SPDX-License-Identifier: LGPL-2.1-or-later

#pragma once

#include <string>

#include <Base/Exception.h>
#include <Base/FileInfo.h>

namespace Gui
{

/// True if \a e is the refusal to save \a fileName because another program changed it on disk;
/// the exception type is lost on its way through Python, so the message is compared too
inline bool isChangedOnDiskError(const Base::Exception& e, const std::string& fileName)
{
    if (dynamic_cast<const Base::FileChangedOnDiskException*>(&e)) {
        return true;
    }
    const Base::FileChangedOnDiskException expected {Base::FileInfo(fileName)};
    return std::string(e.what()) == expected.what();
}

}  // namespace Gui
