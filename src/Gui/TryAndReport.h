// SPDX-License-Identifier: LGPL-2.1-or-later
/***************************************************************************
 *   Copyright (c) 2026 FreeCAD Project Association                        *
 *                                                                         *
 *   This file is part of FreeCAD.                                         *
 *                                                                         *
 *   FreeCAD is free software: you can redistribute it and/or modify it    *
 *   under the terms of the GNU Lesser General Public License as           *
 *   published by the Free Software Foundation, either version 2.1 of the  *
 *   License, or (at your option) any later version.                       *
 *                                                                         *
 *   FreeCAD is distributed in the hope that it will be useful, but        *
 *   WITHOUT ANY WARRANTY; without even the implied warranty of            *
 *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU      *
 *   Lesser General Public License for more details.                       *
 *                                                                         *
 *   You should have received a copy of the GNU Lesser General Public      *
 *   License along with FreeCAD. If not, see                               *
 *   <https://www.gnu.org/licenses/>.                                      *
 *                                                                         *
 **************************************************************************/

#pragma once

#include <utility>

#include <FCGlobal.h>

namespace Gui
{

/// Reports the exception currently being handled; call it only inside a catch block.
GuiExport void reportCurrentException(const char* where);

/**
 * Runs @a func and reports any exception instead of letting it reach Qt, where it
 * cannot be caught reliably (QTBUG-97061, GH-16905). Use it in slots and event handlers
 * that call into App or Python. Returns false if an exception was reported.
 */
template<class Func>
bool tryAndReport(Func&& func, const char* where)
{
    try {
        std::forward<Func>(func)();
        return true;
    }
    catch (...) {
        reportCurrentException(where);
        return false;
    }
}

}  // namespace Gui
