// SPDX-License-Identifier: LGPL-2.1-or-later

/****************************************************************************
 *   Copyright (c) 2024 Ondsel <development@ondsel.com>                     *
 *                                                                          *
 *   This file is part of the FreeCAD CAx development system.               *
 *                                                                          *
 *   This library is free software; you can redistribute it and/or          *
 *   modify it under the terms of the GNU Library General Public            *
 *   License as published by the Free Software Foundation; either           *
 *   version 2 of the License, or (at your option) any later version.       *
 *                                                                          *
 *   This library  is distributed in the hope that it will be useful,       *
 *   but WITHOUT ANY WARRANTY; without even the implied warranty of         *
 *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the          *
 *   GNU Library General Public License for more details.                   *
 *                                                                          *
 *   You should have received a copy of the GNU Library General Public      *
 *   License along with this library; see the file COPYING.LIB. If not,     *
 *   write to the Free Software Foundation, Inc., 59 Temple Place,          *
 *   Suite 330, Boston, MA  02111-1307, USA                                 *
 *                                                                          *
 ****************************************************************************/

#include <gtest/gtest.h>
#include "gmock/gmock.h"

#include <App/Application.h>
#include "App/Document.h"
#include <App/VarSet.h>
#include <App/PropertyLinks.h>
#include <App/PropertyStandard.h>
#include <Base/Parameter.h>
#include <App/Expression.h>
#include <App/ObjectIdentifier.h>
#include <src/App/InitApplication.h>

using ::testing::NotNull;

// NOLINTBEGIN(readability-magic-numbers)

class VarSet: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }

    void SetUp() override
    {
        _docName = App::GetApplication().getUniqueDocumentName("test");
        _doc = App::GetApplication().newDocument(_docName.c_str(), "testUser");
    }

    void TearDown() override
    {
        App::GetApplication().closeDocument(_docName.c_str());
    }

    App::Document* doc()
    {
        return _doc;
    }

private:
    std::string _docName;
    App::Document* _doc {};
};

// Tests whether we can create a VarSet
TEST_F(VarSet, createVarSet)
{
    // Arrange
    const char* nameVarSet = "VarSet";

    // Act
    doc()->addObject("App::VarSet", nameVarSet);
    auto varSet = dynamic_cast<App::VarSet*>(doc()->getObject(nameVarSet));

    // Assert
    EXPECT_THAT(varSet, NotNull());
}

// Tests whether we can add a property to a VarSet
TEST_F(VarSet, addProperty)
{
    // Arrange
    const char* nameVarSet = "VarSet001";
    const long VALUE = 123;

    doc()->addObject("App::VarSet", nameVarSet);
    auto varSet = dynamic_cast<App::VarSet*>(doc()->getObject(nameVarSet));

    // Act
    auto prop = dynamic_cast<App::PropertyInteger*>(
        varSet->addDynamicProperty("App::PropertyInteger", "Variable", "Variables")
    );
    prop->setValue(VALUE);

    // Assert
    EXPECT_EQ(prop->getValue(), VALUE);
}

// NOLINTEND(readability-magic-numbers)

// GH-34223: a use inside the same VarSet is reported by getPropertyUses
TEST_F(VarSet, propertyUsesIncludeOwnExpressions)
{
    auto* varSet = doc()->addObject("App::VarSet", "VarSet");
    auto* var1 = varSet->addDynamicProperty("App::PropertyLength", "var1");
    varSet->addDynamicProperty("App::PropertyLength", "var2");
    varSet->setExpression(
        App::ObjectIdentifier::parse(varSet, "var2"),
        std::shared_ptr<App::Expression>(App::Expression::parse(varSet, "var1"))
    );
    auto uses = App::DocumentObject::getPropertyUses(var1);
    ASSERT_EQ(uses.size(), 1U);
    EXPECT_EQ(uses.begin()->getPropertyName(), "var2");
}

// GH-14993 (measured): a path through a link gives the same value as the direct path only
// with Preferences/Expression/LinkPathValue on; off (default) keeps the old Python value
TEST_F(VarSet, linkPathValueParameter)
{
    auto* vars = doc()->addObject("App::VarSet", "Vars");
    auto* e = static_cast<App::PropertyEnumeration*>(
        vars->addDynamicProperty("App::PropertyEnumeration", "E")
    );
    e->setEnums(std::vector<std::string> {"a", "b", "c"});
    e->setValue("b");
    auto* other = doc()->addObject("App::VarSet", "Other");
    static_cast<App::PropertyLink*>(other->addDynamicProperty("App::PropertyLink", "L"))->setValue(vars);
    auto param = App::GetApplication().GetParameterGroupByPath(
        "User parameter:BaseApp/Preferences/Expression"
    );
    auto eval = [other](const char* text) {
        std::unique_ptr<App::Expression> expr(App::Expression::parse(other, text));
        std::unique_ptr<App::Expression> value(expr->eval());
        return value->toString();
    };
    param->SetBool("LinkPathValue", false);
    EXPECT_EQ(eval("str(Other.L.E)"), "<<b>>");
    param->SetBool("LinkPathValue", true);
    EXPECT_EQ(eval("str(Other.L.E)"), eval("str(Vars.E)"));
    param->RemoveBool("LinkPathValue");
}
