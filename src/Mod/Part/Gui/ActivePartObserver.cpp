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

#include <App/Application.h>
#include <App/Document.h>
#include <App/DocumentObject.h>
#include <App/GeoFeatureGroupExtension.h>
#include <App/GroupExtension.h>
#include <App/Part.h>
#include <Gui/ActiveObjectList.h>
#include <Gui/Application.h>
#include <Gui/Command.h>
#include <Gui/MDIView.h>
#include <Gui/Workbench.h>
#include <Gui/WorkbenchManager.h>
#include <Mod/Part/App/PartFeature.h>

#include "ActivePartObserver.h"


using namespace PartGui;

ActivePartObserver::ActivePartObserver()
{
    // NOLINTBEGIN
    connectNewObject = App::GetApplication().signalNewObject.connect(
        std::bind(&ActivePartObserver::newObject, this, std::placeholders::_1)
    );
    connectBeforeClose = App::GetApplication().signalBeforeCloseTransaction.connect(
        std::bind(&ActivePartObserver::beforeCloseTransaction, this, std::placeholders::_1)
    );
    // NOLINTEND
}

void ActivePartObserver::newObject(const App::DocumentObject& obj)
{
    const App::Document* doc = obj.getDocument();
    if (!doc || doc->isPerformingTransaction() || doc->testStatus(App::Document::Restoring)
        || !obj.isDerivedFrom<Part::Feature>()) {
        return;
    }
    auto workbench = Gui::WorkbenchManager::instance()->active();
    if (workbench && workbench->name() == "PartWorkbench") {
        created.emplace_back(&obj);
    }
}

void ActivePartObserver::beforeCloseTransaction(bool abort)
{
    std::vector<App::DocumentObjectT> objects;
    objects.swap(created);
    auto view = Gui::Application::Instance->activeView();
    auto part = view && !abort ? view->getActiveObject<App::Part*>(PARTKEY) : nullptr;
    if (!part) {
        return;
    }
    for (const auto& ref : objects) {
        App::DocumentObject* obj = ref.getObject();
        // only a result that nothing uses yet and that is still at the document root
        if (!obj || obj->getDocument() != part->getDocument() || !obj->getInList().empty()
            || App::GroupExtension::getGroupOfObject(obj)
            || App::GeoFeatureGroupExtension::getGroupOfObject(obj)) {
            continue;
        }
        // and only if everything it is made from lives in the active Part
        const auto sources = obj->getOutList();
        bool inside = !sources.empty();
        for (auto source : sources) {
            inside = inside && part->hasObject(source, true);
        }
        if (!inside) {
            continue;
        }
        Gui::Command::doCommand(
            Gui::Command::Doc,
            "App.getDocument('%s').getObject('%s').addObject(App.getDocument('%s').getObject('%s')"
            ")",
            part->getDocument()->getName(),
            part->getNameInDocument(),
            obj->getDocument()->getName(),
            obj->getNameInDocument()
        );
    }
}
