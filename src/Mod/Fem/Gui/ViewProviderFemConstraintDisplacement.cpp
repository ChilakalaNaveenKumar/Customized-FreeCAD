// SPDX-License-Identifier: LGPL-2.1-or-later

/***************************************************************************
 *   Copyright (c) 2015 FreeCAD Developers                                 *
 *   Authors: Michael Hindley <hindlemp@eskom.co.za>                       *
 *            Ruan Olwagen <olwager@eskom.co.za>                           *
 *            Oswald van Ginkel <vginkeo@eskom.co.za>                      *
 *   Based on Force constraint by Jan Rheinländer                          *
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


#include <Inventor/nodes/SoSeparator.h>
#include <Inventor/nodes/SoSwitch.h>


#include "Mod/Fem/App/FemConstraintDisplacement.h"
#include "TaskFemConstraintDisplacement.h"
#include "ViewProviderFemConstraintDisplacement.h"
#include <Gui/Control.h>


using namespace FemGui;

PROPERTY_SOURCE(FemGui::ViewProviderFemConstraintDisplacement, FemGui::ViewProviderFemConstraintOnBoundary)

ViewProviderFemConstraintDisplacement::ViewProviderFemConstraintDisplacement()
{
    sPixmap = "FEM_ConstraintDisplacement";
    loadSymbol(resourceSymbolDir / "ConstraintDisplacement.iv");
    ShapeAppearance.setDiffuseColor(0.2f, 0.3f, 0.2f);

    // do not rotate symbol according to boundary normal
    setRotateSymbol(false);
}

ViewProviderFemConstraintDisplacement::~ViewProviderFemConstraintDisplacement() = default;

bool ViewProviderFemConstraintDisplacement::setEdit(int ModNum)
{
    if (ModNum == ViewProvider::Default) {
        Gui::Control().closeDialog();
        // clear the selection (convenience)
        Gui::Selection().clearSelection();
        Gui::Control().showDialog(new TaskDlgFemConstraintDisplacement(this));

        return true;
    }
    else {
        return ViewProviderFemConstraintOnBoundary::setEdit(ModNum);
    }
}

void ViewProviderFemConstraintDisplacement::setSymbolVisible(int index, bool visible)
{
    // the symbol is not there before the view provider is attached
    SoSeparator* symbol = getSymbolSeparator();
    if (!symbol || index >= symbol->getNumChildren()) {
        return;
    }
    if (auto sw = dynamic_cast<SoSwitch*>(symbol->getChild(index))) {
        sw->whichChild.setValue(visible ? 0 : -1);
    }
}

void ViewProviderFemConstraintDisplacement::updateData(const App::Property* prop)
{
    Fem::ConstraintDisplacement* pcConstraint = this->getObject<Fem::ConstraintDisplacement>();

    if (prop == &pcConstraint->xFree) {
        setSymbolVisible(0, !pcConstraint->xFree.getValue());
    }
    else if (prop == &pcConstraint->yFree) {
        setSymbolVisible(1, !pcConstraint->yFree.getValue());
    }
    else if (prop == &pcConstraint->zFree) {
        setSymbolVisible(2, !pcConstraint->zFree.getValue());
    }
    else if (prop == &pcConstraint->rotxFree) {
        setSymbolVisible(3, !pcConstraint->rotxFree.getValue());
    }
    else if (prop == &pcConstraint->rotyFree) {
        setSymbolVisible(4, !pcConstraint->rotyFree.getValue());
    }
    else if (prop == &pcConstraint->rotzFree) {
        setSymbolVisible(5, !pcConstraint->rotzFree.getValue());
    }
    else {
        ViewProviderFemConstraint::updateData(prop);
    }
}
