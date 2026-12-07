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

#include <exception>

#include <FCConfig.h>

#include <QCoreApplication>

#include <Base/Console.h>
#include <Base/Exception.h>
#include <Base/Interpreter.h>

#include "TryAndReport.h"

void Gui::reportCurrentException(const char* where)
{
    // https://github.com/FreeCAD/FreeCAD/issues/16905
    const char* exceptionWarning =
#if FC_DEBUG
        "Exceptions must be caught before they go through Qt."
        " Ignoring this will cause crashes on some systems.\n";
#else
        "";
#endif

    try {
        throw;
    }
    catch (const Base::SystemExitException& e) {
        QCoreApplication::exit(e.getExitCode());
    }
    catch (const Base::Exception& e) {
        Base::Console().error(
            "Unhandled Base::Exception caught in {}.\nThe error message is: {}\n{}",
            where,
            e.what(),
            exceptionWarning
        );
    }
    catch (const std::exception& e) {
        Base::Console().error(
            "Unhandled std::exception caught in {}.\nThe error message is: {}\n{}",
            where,
            e.what(),
            exceptionWarning
        );
    }
    catch (...) {
        Base::Console().error("Unhandled unknown exception caught in {}.\n{}", where, exceptionWarning);
    }
}
