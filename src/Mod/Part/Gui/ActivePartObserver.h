// SPDX-License-Identifier: LGPL-2.1-or-later

/***************************************************************************
 *   This file is part of the FreeCAD CAx development system.              *
 *                                                                         *
 *   This library is free software; you can redistribute it and/or         *
 *   modify it under the terms of the GNU Library General Public           *
 *   License as published by the Free Software Foundation; either          *
 *   version 2 of the License, or (at your option) any later version.      *
 *                                                                         *
 *   This library  is distributed in the hope that it will be useful,      *
 *   but WITHOUT ANY WARRANTY; without even the implied warranty of        *
 *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the         *
 *   GNU Library General Public License for more details.                  *
 *                                                                         *
 *   You should have received a copy of the GNU Library General Public     *
 *   License along with this library; see the file COPYING.LIB. If not,    *
 *   write to the Free Software Foundation, Inc., 59 Temple Place,         *
 *   Suite 330, Boston, MA  02111-1307, USA                                *
 *                                                                         *
 ***************************************************************************/

#pragma once

#include <vector>

#include <fastsignals/signal.h>

#include <App/DocumentObserver.h>

namespace App
{
class DocumentObject;
}

namespace PartGui
{

/// Puts the results of Part workbench commands into the active Part of their operands.
class ActivePartObserver
{
public:
    ActivePartObserver();

private:
    void newObject(const App::DocumentObject& obj);
    void beforeCloseTransaction(bool abort);

    std::vector<App::DocumentObjectT> created;
    fastsignals::scoped_connection connectNewObject;
    fastsignals::scoped_connection connectBeforeClose;
};

}  // namespace PartGui
