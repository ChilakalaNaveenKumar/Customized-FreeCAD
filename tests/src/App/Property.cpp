// SPDX-License-Identifier: LGPL-2.1-or-later

/****************************************************************************
 *   Copyright (c) 2024 Werner Mayer <wmayer[at]users.sourceforge.net>      *
 *   Copyright (c) 2025 Pieter Hijma <info@pieterhijma.net>                 *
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

#include <limits>

#include <FCConfig.h>

#include <Base/Writer.h>
#include <Base/Reader.h>
#include <Base/Interpreter.h>

#include <App/Application.h>
#include <App/Document.h>
#include <App/Expression.h>
#include <App/ObjectIdentifier.h>
#include <App/PropertyGeo.h>
#include <App/PropertyLinks.h>
#include <App/PropertyPythonObject.h>
#include <App/PropertyStandard.h>
#include <App/PropertyUnits.h>
#include <App/VarSet.h>

#include <src/App/InitApplication.h>

#include <xercesc/util/PlatformUtils.hpp>

#include "Property.h"

TEST(PropertyLink, TestSetValues)
{
    App::PropertyLinkSubList prop;
    std::vector<App::DocumentObject*> objs {nullptr, nullptr};
    std::vector<const char*> subs {"Sub1", "Sub2"};
    prop.setValues(objs, subs);
    const auto& sub = prop.getSubValues();
    EXPECT_EQ(sub.size(), 2);
    EXPECT_EQ(sub[0], "Sub1");
    EXPECT_EQ(sub[1], "Sub2");
}

class PropertyFloatTest: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        XERCES_CPP_NAMESPACE::XMLPlatformUtils::Initialize();
    }
};

TEST_F(PropertyFloatTest, testWriteRead)
{
#if defined(FC_OS_LINUX) || defined(FC_OS_BSD)
    setlocale(LC_ALL, "");
    setlocale(LC_NUMERIC, "C");  // avoid rounding of floating point numbers
#endif
    double value = 1.2345;
    App::PropertyFloat prop;
    prop.setValue(value);
    Base::StringWriter writer;
    prop.Save(writer);

    std::string str = "<?xml version='1.0' encoding='utf-8'?>\n";
    str.append("<Property name='Length' type='App::PropertyFloat'>\n");
    str.append(writer.getString());
    str.append("</Property>\n");

    std::stringstream data(str);
    Base::XMLReader reader("Document.xml", data);
    App::PropertyFloat prop2;
    prop2.Restore(reader);
    EXPECT_DOUBLE_EQ(prop2.getValue(), value);
}

App::Document* RenameProperty::doc {nullptr};

// Tests whether we can rename a property
TEST_F(RenameProperty, simple)
{
    // Act
    bool isRenamed = varSet->renameDynamicProperty(prop, "NewName");

    // Assert
    EXPECT_TRUE(isRenamed);
    EXPECT_STREQ(varSet->getPropertyName(prop), "NewName");
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Variable"), nullptr);
    EXPECT_EQ(varSet->getDynamicPropertyByName("NewName"), prop);
}

// Tests whether we can rename a property from Python
TEST_F(RenameProperty, fromPython)
{
    // Act
    Base::Interpreter().runString(
        "App.ActiveDocument.getObject('VarSet').renameProperty('Variable', 'NewName')"
    );

    // Assert
    EXPECT_STREQ(varSet->getPropertyName(prop), "NewName");
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Variable"), nullptr);
    EXPECT_EQ(varSet->getDynamicPropertyByName("NewName"), prop);
}

// Tests whether we can rename a property in a chain
TEST_F(RenameProperty, chain)
{
    // Act 1
    bool isRenamed = varSet->renameDynamicProperty(prop, "Name1");

    // Assert 1
    EXPECT_TRUE(isRenamed);
    EXPECT_STREQ(varSet->getPropertyName(prop), "Name1");
    EXPECT_EQ(varSet->getDynamicPropertyByName("Variable"), nullptr);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Name1"), prop);

    // Act 2
    auto prop1 = freecad_cast<App::PropertyInteger*>(varSet->getDynamicPropertyByName("Name1"));
    isRenamed = varSet->renameDynamicProperty(prop1, "Name2");

    // Assert 2
    EXPECT_TRUE(isRenamed);
    EXPECT_EQ(prop, prop1);
    EXPECT_STREQ(varSet->getPropertyName(prop1), "Name2");
    EXPECT_EQ(varSet->getDynamicPropertyByName("Name1"), nullptr);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Name2"), prop1);
}

// Tests whether we can rename a static property
TEST_F(RenameProperty, staticProperty)
{
    // Arrange
    App::Property* prop = varSet->getPropertyByName("Label");

    // Act
    bool isRenamed = varSet->renameDynamicProperty(prop, "MyLabel");

    // Assert
    EXPECT_FALSE(isRenamed);
    EXPECT_STREQ(varSet->getPropertyName(prop), "Label");
    EXPECT_EQ(varSet->getDynamicPropertyByName("MyLabel"), nullptr);
}

// Tests whether we can rename a static property from Python
TEST_F(RenameProperty, staticPropertyFromPython)
{
    // Arrange
    App::Property* prop = varSet->getPropertyByName("Label");

    // Act / Assert
    EXPECT_THROW(
        Base::Interpreter().runString(
            "App.ActiveDocument.getObject('VarSet006').renameProperty('Label', 'NewName')"
        ),
        Base::Exception
    );

    // Assert
    EXPECT_STREQ(varSet->getPropertyName(prop), "Label");
    EXPECT_EQ(varSet->getDynamicPropertyByName("NewName"), nullptr);
}

// Tests whether we can rename a locked property
TEST_F(RenameProperty, lockedProperty)
{
    // Arrange
    prop->setStatus(App::Property::LockDynamic, true);

    // Act / Assert
    EXPECT_THROW(varSet->renameDynamicProperty(prop, "NewName"), Base::RuntimeError);

    // Assert
    EXPECT_STREQ(varSet->getPropertyName(prop), "Variable");
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Variable"), prop);
    EXPECT_EQ(varSet->getDynamicPropertyByName("NewName"), nullptr);
}

// Tests whether we can rename to a property that already exists
TEST_F(RenameProperty, toExistingProperty)
{
    // Arrange
    App::Property* prop2 = varSet->addDynamicProperty("App::PropertyInteger", "Variable2", "Variables");

    // Act / Assert
    EXPECT_THROW(varSet->renameDynamicProperty(prop2, "Variable"), Base::NameError);

    // Assert
    EXPECT_STREQ(varSet->getPropertyName(prop), "Variable");
    EXPECT_STREQ(varSet->getPropertyName(prop2), "Variable2");
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Variable"), prop);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Variable2"), prop2);
}

// Tests whether we can rename to a property that is invalid
TEST_F(RenameProperty, toInvalidProperty)
{
    // Act / Assert
    EXPECT_THROW(varSet->renameDynamicProperty(prop, "0Variable"), Base::NameError);

    // Assert
    EXPECT_STREQ(varSet->getPropertyName(prop), "Variable");
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Variable"), prop);
    EXPECT_EQ(varSet->getDynamicPropertyByName("0Variable"), nullptr);
}

// Tests whether we can rename a property that is used in an expression in the same container
TEST_F(RenameProperty, updateExpressionSameContainer)
{
    // Arrange
    const auto* prop2 = freecad_cast<App::PropertyInteger*>(
        varSet->addDynamicProperty("App::PropertyInteger", "Variable2", "Variables")
    );

    App::ObjectIdentifier path(*prop2);
    std::shared_ptr<App::Expression> expr(App::Expression::parse(varSet, "Variable"));
    varSet->setExpression(path, expr);
    varSet->ExpressionEngine.execute();

    // Assert before the rename
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(prop2->getValue(), value);

    // Act
    bool isRenamed = varSet->renameDynamicProperty(prop, "NewName");
    varSet->ExpressionEngine.execute();

    // Assert after the rename
    EXPECT_TRUE(isRenamed);
    EXPECT_STREQ(varSet->getPropertyName(prop), "NewName");
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Variable"), nullptr);
    EXPECT_EQ(varSet->getDynamicPropertyByName("NewName"), prop);
    EXPECT_EQ(prop2->getValue(), value);
}

// Tests whether we can rename a property that is used in an expression in a different container
TEST_F(RenameProperty, updateExpressionDifferentContainer)
{
    // Arrange
    auto* varSet2 = freecad_cast<App::VarSet*>(doc->addObject("App::VarSet", "VarSet2"));
    const auto* prop2 = freecad_cast<App::PropertyInteger*>(
        varSet2->addDynamicProperty("App::PropertyInteger", "Variable2", "Variables")
    );

    App::ObjectIdentifier path(*prop2);
    std::shared_ptr<App::Expression> expr(App::Expression::parse(varSet, "VarSet.Variable"));
    varSet2->setExpression(path, expr);
    varSet2->ExpressionEngine.execute();

    // Assert before the rename
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(prop2->getValue(), value);

    // Act
    bool isRenamed = varSet->renameDynamicProperty(prop, "NewName");
    varSet2->ExpressionEngine.execute();

    // Assert after the rename
    EXPECT_TRUE(isRenamed);
    EXPECT_STREQ(varSet->getPropertyName(prop), "NewName");
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Variable"), nullptr);
    EXPECT_EQ(varSet->getDynamicPropertyByName("NewName"), prop);
    EXPECT_EQ(prop2->getValue(), value);

    // Tear down
    doc->removeObject(varSet2->getNameInDocument());
}

// Tests whether we can rename a property that is used in an expression in a different document
TEST_F(RenameProperty, updateExpressionDifferentDocument)
{
    // Arrange
    std::string docName = App::GetApplication().getUniqueDocumentName("test2");
    App::Document* doc2 = App::GetApplication().newDocument(docName.c_str(), "testUser");

    auto* varSet2 = freecad_cast<App::VarSet*>(doc2->addObject("App::VarSet", "VarSet2"));
    const auto* prop2 = freecad_cast<App::PropertyInteger*>(
        varSet2->addDynamicProperty("App::PropertyInteger", "Variable2", "Variables")
    );

    App::ObjectIdentifier path(*prop2);
    std::shared_ptr<App::Expression> expr(App::Expression::parse(varSet, "test#VarSet.Variable"));
    doc->saveAs("test.FCStd");
    doc2->saveAs("test2.FCStd");
    varSet2->setExpression(path, expr);
    varSet2->ExpressionEngine.execute();

    // Assert before the rename
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(prop2->getValue(), value);

    // Act
    bool isRenamed = varSet->renameDynamicProperty(prop, "NewName");
    varSet2->ExpressionEngine.execute();

    // Assert after the rename
    EXPECT_TRUE(isRenamed);
    EXPECT_STREQ(varSet->getPropertyName(prop), "NewName");
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Variable"), nullptr);
    EXPECT_EQ(varSet->getDynamicPropertyByName("NewName"), prop);
    EXPECT_EQ(prop2->getValue(), value);

    // Tear down
    doc2->removeObject(varSet2->getNameInDocument());
    App::GetApplication().closeDocument(doc2->getName());
}

// Test if we can rename a property which value is the result of an expression
TEST_F(RenameProperty, withExpression)
{
    // Arrange
    auto* prop2 = freecad_cast<App::PropertyInteger*>(
        varSet->addDynamicProperty("App::PropertyInteger", "Variable2", "Variables")
    );
    prop2->setValue(value);

    App::ObjectIdentifier path(*prop);
    std::shared_ptr<App::Expression> expr(App::Expression::parse(varSet, "Variable2"));
    varSet->setExpression(path, expr);
    varSet->ExpressionEngine.execute();

    // Assert before the rename
    EXPECT_EQ(prop2->getValue(), value);
    EXPECT_EQ(prop->getValue(), value);

    // Act
    bool isRenamed = varSet->renameDynamicProperty(prop, "NewName");
    varSet->ExpressionEngine.execute();

    // Assert after the rename
    EXPECT_TRUE(isRenamed);
    EXPECT_STREQ(varSet->getPropertyName(prop), "NewName");
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Variable"), nullptr);
    EXPECT_EQ(varSet->getDynamicPropertyByName("NewName"), prop);

    // Act
    prop2->setValue(value + 1);
    varSet->ExpressionEngine.execute();

    // Assert
    EXPECT_EQ(prop2->getValue(), value + 1);
    EXPECT_EQ(prop->getValue(), value + 1);
}

// Tests whether we can rename a property and undo it
TEST_F(RenameProperty, undo)
{
    // Act
    bool isRenamed = false;
    {
        doc->openTransaction("Rename Property");
        isRenamed = varSet->renameDynamicProperty(prop, "NewName");
        doc->commitTransaction();
    }

    // Assert
    EXPECT_TRUE(isRenamed);
    EXPECT_STREQ(varSet->getPropertyName(prop), "NewName");
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Variable"), nullptr);
    EXPECT_EQ(varSet->getDynamicPropertyByName("NewName"), prop);

    // Act: Undo the rename
    bool undone = doc->undo();

    // Assert: The property should be back to its original name and value
    EXPECT_TRUE(undone);
    EXPECT_STREQ(varSet->getPropertyName(prop), "Variable");
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Variable"), prop);
    EXPECT_EQ(varSet->getDynamicPropertyByName("NewName"), nullptr);
}


// Tests whether we can rename a property, undo, and redo it
TEST_F(RenameProperty, redo)
{
    // Act
    bool isRenamed = false;
    {
        doc->openTransaction("Rename Property");
        isRenamed = varSet->renameDynamicProperty(prop, "NewName");
        doc->commitTransaction();
    }

    // Assert
    EXPECT_TRUE(isRenamed);
    EXPECT_STREQ(varSet->getPropertyName(prop), "NewName");
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Variable"), nullptr);
    EXPECT_EQ(varSet->getDynamicPropertyByName("NewName"), prop);

    // Act: Undo the rename
    bool undone = doc->undo();

    // Assert: The property should be back to its original name and value
    EXPECT_TRUE(undone);
    EXPECT_STREQ(varSet->getPropertyName(prop), "Variable");
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Variable"), prop);
    EXPECT_EQ(varSet->getDynamicPropertyByName("NewName"), nullptr);

    // Act: Redo the rename
    bool redone = doc->redo();
    EXPECT_TRUE(redone);
    EXPECT_STREQ(varSet->getPropertyName(prop), "NewName");
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(varSet->getDynamicPropertyByName("Variable"), nullptr);
    EXPECT_EQ(varSet->getDynamicPropertyByName("NewName"), prop);
}

/*
 * For these tests we have the following variables that correspond to the
 * following names:
 *
 * The documents:
 * - doc1: "test"
 * - doc2: "test1"
 *
 * The VarSet objects in doc1 are:
 * - varSet1Doc1: "VarSet"
 * - varSet2Doc1: "VarSet001"
 *
 * The VarSet object in doc2 is:
 * - varSetDoc2: "VarSet"
 *
 * The property to move:
 * - prop: "Variable" and is an integer with value 123 and is initially in varSet1Doc1.
 */

void MoveProperty::assertMovedProperty(App::Property* property, App::DocumentObject* target)

{
    ASSERT_TRUE(property != nullptr);
    EXPECT_EQ(property->getContainer(), target);
    EXPECT_EQ(varSet1Doc1->getDynamicPropertyByName("Variable"), nullptr);

    auto* movedPropWithType = freecad_cast<App::PropertyInteger*>(
        target->getDynamicPropertyByName("Variable")
    );
    ASSERT_TRUE(movedPropWithType != nullptr);
    EXPECT_EQ(movedPropWithType->getValue(), value);
}

// Helper function to test moving a property
void MoveProperty::testMoveProperty(App::DocumentObject* target)
{
    // Act
    App::Property* movedProp = varSet1Doc1->moveDynamicProperty(prop, target);

    assertMovedProperty(movedProp, target);
    // Assert
}

// Tests whether we can move a property to a different container
// test#VarSet.Variable -> test#VarSet001.Variable
TEST_F(MoveProperty, simple)
{
    testMoveProperty(varSet2Doc1);
}

// Tests whether we can move a property to a container in a different document
// test#VarSet.Variable -> test1#VarSet.Variable
TEST_F(MoveProperty, otherDoc)
{
    testMoveProperty(varSetDoc2);
}

// Tests whether we can move a static property
// test#Cube.Length -> FAIL
TEST_F(MoveProperty, staticProperty)
{
    // Arrange
    App::DocumentObject* cube = doc1->addObject("Part::Box", "Cube");
    App::Property* prop = cube->getPropertyByName("Length");

    // Act
    EXPECT_THROW(varSet1Doc1->moveDynamicProperty(prop, varSet2Doc1), Base::RuntimeError);

    // Assert
    EXPECT_EQ(cube->getPropertyByName("Length"), prop);
    EXPECT_EQ(varSet2Doc1->getDynamicPropertyByName("Length"), nullptr);

    // Tear down
    doc1->removeObject(cube->getNameInDocument());
}

// Tests whether we can move a static property
// test#VarSet.Variable (locked) -> FAIL
TEST_F(MoveProperty, lockedProperty)
{
    // Arrange
    prop->setStatus(App::Property::LockDynamic, true);

    // Act / Assert
    EXPECT_THROW(varSet1Doc1->moveDynamicProperty(prop, varSet2Doc1), Base::RuntimeError);
    EXPECT_EQ(varSet1Doc1->getPropertyByName("Variable"), prop);
}

// Tests whether we can move to a property that already exists
// test#VarSet.Variable -> test#VarSet001.Variable (already existing): FAIL
TEST_F(MoveProperty, toExistingProperty)
{
    // Arrange
    App::Property* prop2
        = varSet2Doc1->addDynamicProperty("App::PropertyInteger", "Variable", "Variables");

    // Act / Assert
    EXPECT_THROW(varSet1Doc1->moveDynamicProperty(prop, varSet2Doc1), Base::NameError);

    EXPECT_EQ(varSet1Doc1->getPropertyByName("Variable"), prop);
    EXPECT_EQ(varSet2Doc1->getPropertyByName("Variable"), prop2);
}

void MoveProperty::testMovePropertyExpressionWithAct(
    App::DocumentObject* sourceProp2,
    App::DocumentObject* target,
    const char* exprString,
    const std::function<App::Property*()>& act
)
{
    // Arrange
    const auto* prop2 = freecad_cast<App::PropertyInteger*>(
        sourceProp2->addDynamicProperty("App::PropertyInteger", "Variable2", "Variables")
    );

    App::ObjectIdentifier path(*prop2);
    std::shared_ptr<App::Expression> expr(App::Expression::parse(varSet1Doc1, "Variable"));
    doc1->saveAs("test.FCStd");
    doc2->saveAs("test1.FCStd");

    sourceProp2->setExpression(path, expr);
    sourceProp2->ExpressionEngine.execute();

    // Assert before the move
    EXPECT_EQ(prop->getValue(), value);
    EXPECT_EQ(prop2->getValue(), value);

    // Act
    App::Property* movedProp = act();
    sourceProp2->ExpressionEngine.execute();

    // Assert after the move
    ASSERT_TRUE(movedProp != nullptr);
    EXPECT_EQ(varSet1Doc1->getPropertyByName("Variable"), nullptr);

    auto* movedPropWithType = freecad_cast<App::PropertyInteger*>(
        target->getDynamicPropertyByName("Variable")
    );
    ASSERT_TRUE(movedPropWithType != nullptr);
    EXPECT_EQ(movedPropWithType->getValue(), value);
    EXPECT_STREQ(
        sourceProp2->ExpressionEngine.getExpressions().begin()->second->toString().c_str(),
        exprString
    );
}

void MoveProperty::testMovePropertyExpression(
    App::DocumentObject* sourceProp2,
    App::DocumentObject* target,
    const char* exprString
)
{
    auto act = [this, target]() -> App::Property* {
        return varSet1Doc1->moveDynamicProperty(prop, target);
    };
    testMovePropertyExpressionWithAct(sourceProp2, target, exprString, act);
}

// Tests whether we can move a property that is used in an expression in the
// originating container
// test#VarSet.Variable -> test#VarSet001.Variable where
// test#VarSet.Variable2 = Variable -> test#VarSet.Variable2 = VarSet001.Variable
TEST_F(MoveProperty, updateExpressionOriginatingContainer)
{
    testMovePropertyExpression(varSet1Doc1, varSet2Doc1, "VarSet001.Variable");
}

// Tests whether we can move a property that is used in an expression in the
// target container
// test#VarSet.Variable -> test#VarSet001.Variable where
// test#VarSet001.Variable2 = VarSet.Variable -> test#VarSet001.Variable2 = Variable
TEST_F(MoveProperty, updateExpressionTargetContainer)
{
    testMovePropertyExpression(varSet2Doc1, varSet2Doc1, "Variable");
}

// Tests whether we can move a property to another document that is used in an
// expression in the originating container
// test#VarSet.Variable -> test1#VarSet.Variable where
// test#VarSet.Variable2 = Variable -> test#VarSet.Variable2 = test1#VarSet.Variable
TEST_F(MoveProperty, updateExpressionOriginatingContainerOtherDoc)
{
    testMovePropertyExpression(varSet1Doc1, varSetDoc2, "test1#VarSet.Variable");
}

// Tests whether we can move a property to another document that is used in an
// expression in the target container
// test#VarSet.Variable -> test1#VarSet.Variable where
// test1#VarSet.Variable2 = test#VarSet.Variable -> test1#VarSet.Variable2 = Variable
TEST_F(MoveProperty, updateExpressionTargetContainerOtherDoc)
{
    testMovePropertyExpression(varSetDoc2, varSetDoc2, "Variable");
}

// Tests whether we can move a property that obtains its value from an expression.
// test#VarSet.Variable -> test#VarSet001.Variable where
// test#VarSet.Variable = Variable2 -> test#VarSet001.Variable = VarSet.Variable2
TEST_F(MoveProperty, updateExpressionMovedProp)
{
    // Arrange
    auto* prop2 = freecad_cast<App::PropertyInteger*>(
        varSet1Doc1->addDynamicProperty("App::PropertyInteger", "Variable2", "Variables")
    );
    int valueVar2 = 10;
    prop2->setValue(valueVar2);

    App::ObjectIdentifier path(*prop);
    std::shared_ptr<App::Expression> expr(App::Expression::parse(varSet1Doc1, "Variable2"));
    varSet1Doc1->setExpression(path, expr);
    varSet1Doc1->ExpressionEngine.execute();

    // Assert before the move
    EXPECT_EQ(prop->getValue(), valueVar2);
    EXPECT_EQ(prop2->getValue(), valueVar2);

    // Act
    App::Property* movedProp = nullptr;
    movedProp = varSet1Doc1->moveDynamicProperty(prop, varSet2Doc1);
    varSet1Doc1->ExpressionEngine.execute();
    varSet2Doc1->ExpressionEngine.execute();

    // Assert after the move
    ASSERT_TRUE(movedProp != nullptr);
    EXPECT_EQ(varSet1Doc1->getPropertyByName("Variable"), nullptr);
    EXPECT_EQ(varSet1Doc1->ExpressionEngine.getExpressions().size(), 0);

    auto* movedPropWithType = freecad_cast<App::PropertyInteger*>(
        varSet2Doc1->getDynamicPropertyByName("Variable")
    );
    ASSERT_TRUE(movedPropWithType != nullptr);
    EXPECT_EQ(movedPropWithType->getValue(), valueVar2);

    std::map<App::ObjectIdentifier, const App::Expression*> expressions
        = varSet2Doc1->ExpressionEngine.getExpressions();
    ASSERT_EQ(expressions.size(), 1);
    EXPECT_STREQ(expressions.begin()->first.getPropertyName().c_str(), "Variable");
    EXPECT_STREQ(expressions.begin()->second->toString().c_str(), "VarSet.Variable2");
}

void MoveProperty::testUndoProperty(App::DocumentObject* target)
{
    // Act
    App::Property* movedProp = nullptr;
    {
        doc1->openTransaction("Move Property");
        movedProp = varSet1Doc1->moveDynamicProperty(prop, target);
        doc1->commitTransaction();
    }

    // Assert
    assertMovedProperty(movedProp, target);

    // Act: Undo the move
    bool undone = doc1->undo();

    // Assert: The property should be back to its original container and value
    EXPECT_TRUE(undone);
    auto* originalProp = freecad_cast<App::PropertyInteger*>(
        varSet1Doc1->getDynamicPropertyByName("Variable")
    );
    ASSERT_TRUE(originalProp != nullptr);
    EXPECT_EQ(originalProp->getValue(), value);
    EXPECT_EQ(target->getPropertyByName("Variable"), nullptr);
}

// Tests whether we can move a property and undo it
// test#VarSet.Variable -> test#VarSet001.Variable and back
TEST_F(MoveProperty, undo)
{
    testUndoProperty(varSet2Doc1);
}

// Tests whether we can move a property to a container in a different document
// test#VarSet.Variable -> test1#VarSet.Variable and back
TEST_F(MoveProperty, undoOtherDoc)
{
    testUndoProperty(varSetDoc2);
}

void MoveProperty::testUndoMovePropertyExpression(
    App::DocumentObject* sourceProp2,
    App::DocumentObject* target,
    const char* exprString,
    const char* exprStringAfterUndo
)
{
    // Arrange
    auto act = [this, target] {
        App::Property* movedProp = nullptr;
        {
            doc1->openTransaction("Move Property");
            movedProp = varSet1Doc1->moveDynamicProperty(prop, target);
            doc1->commitTransaction();
        }
        return movedProp;
    };


    testMovePropertyExpressionWithAct(sourceProp2, target, exprString, act);

    // Act: Undo the move
    bool undone = doc1->undo();

    doc1->recompute();
    doc2->recompute();
    sourceProp2->ExpressionEngine.execute();

    // Assert
    EXPECT_TRUE(undone);
    auto* originalProp = freecad_cast<App::PropertyInteger*>(
        varSet1Doc1->getDynamicPropertyByName("Variable")
    );
    ASSERT_TRUE(originalProp != nullptr);
    EXPECT_EQ(originalProp->getValue(), value);
    EXPECT_STREQ(
        sourceProp2->ExpressionEngine.getExpressions().begin()->second->toString().c_str(),
        exprStringAfterUndo
    );

    EXPECT_EQ(target->getPropertyByName("Variable"), nullptr);
}

// Tests whether we can undo a move of a property that is used in an expression
// in the originating container.
//
// test#VarSet.Variable -> test#VarSet001.Variable where
// test#VarSet.Variable2 = Variable -> test#VarSet.Variable2 = VarSet001.Variable
// and back
TEST_F(MoveProperty, undoExpressionOriginatingContainer)
{
    testUndoMovePropertyExpression(varSet1Doc1, varSet2Doc1, "VarSet001.Variable", "Variable");
}

// Tests whether we can undo a move of a property that is used in an expression
// in the target container.
//
// test#VarSet.Variable -> test#VarSet001.Variable where
// test#VarSet001.Variable2 = VarSet.Variable -> test#VarSet001.Variable2 = Variable
// and back
TEST_F(MoveProperty, undoExpressionTargetContainer)
{
    testUndoMovePropertyExpression(varSet2Doc1, varSet2Doc1, "Variable", "VarSet.Variable");
}

// Tests whether we can undo a move of a property that is used in an expression
// in the originating container.
//
// test#VarSet.Variable -> test1#VarSet.Variable where
// test#VarSet.Variable2 = Variable -> test#VarSet.Variable2 = test1#VarSet.Variable
// and back
TEST_F(MoveProperty, undoExpressionOriginatingContainerOtherDoc)
{
    testUndoMovePropertyExpression(varSet1Doc1, varSetDoc2, "test1#VarSet.Variable", "Variable");
}

// Tests whether we can undo a move of a property that is used in an expression
// in the target container.
//
// test#VarSet.Variable -> test1#VarSet.Variable where
// test1#VarSet.Variable2 = test#VarSet.Variable -> test1#VarSet.Variable2 = Variable
// and back
TEST_F(MoveProperty, undoExpressionTargetContainerOtherDoc)
{
    testUndoMovePropertyExpression(varSetDoc2, varSetDoc2, "Variable", "test#VarSet.Variable");
}

// Tests whether we can undo and redo a property move
//
// test#VarSet.Variable -> test#VarSet001.Variable and back and back again.
TEST_F(MoveProperty, redoSimple)
{
    testUndoProperty(varSet2Doc1);
    // Act: Redo the move
    bool redone = doc1->redo();

    // Assert: The property should be moved to the new container again
    EXPECT_TRUE(redone);
    App::Property* movedPropWithType = freecad_cast<App::PropertyInteger*>(
        varSet2Doc1->getDynamicPropertyByName("Variable")
    );
    assertMovedProperty(movedPropWithType, varSet2Doc1);
}

// Tests whether we can undo and redo a property move to a different document
//
// test#VarSet.Variable -> test1#VarSet001.Variable and back and back again.
TEST_F(MoveProperty, redoOtherDoc)
{
    testUndoProperty(varSetDoc2);

    // Act: Redo the move
    bool redone = doc1->redo();
    doc1->recompute();
    doc2->recompute();

    // Assert: The property should be moved to the new container again
    EXPECT_TRUE(redone);
    App::Property* movedPropWithType = freecad_cast<App::PropertyInteger*>(
        varSetDoc2->getDynamicPropertyByName("Variable")
    );
    assertMovedProperty(movedPropWithType, varSetDoc2);
}

void MoveProperty::testRedoMovePropertyExpression(
    App::DocumentObject* sourceProp2,
    App::DocumentObject* target,
    const char* exprString,
    const char* exprStringAfterUndo
)
{
    testUndoMovePropertyExpression(sourceProp2, target, exprString, exprStringAfterUndo);

    bool redone = doc1->redo();
    doc1->recompute();
    doc2->recompute();
    sourceProp2->ExpressionEngine.execute();

    // Assert: The property should be moved to the target container again
    EXPECT_TRUE(redone);
    auto* movedPropWithType = freecad_cast<App::PropertyInteger*>(
        target->getDynamicPropertyByName("Variable")
    );
    ASSERT_TRUE(movedPropWithType != nullptr);
    EXPECT_EQ(movedPropWithType->getValue(), value);
    EXPECT_STREQ(
        sourceProp2->ExpressionEngine.getExpressions().begin()->second->toString().c_str(),
        exprString
    );
}

// Tests whether we can undo and redo a move of a property that is used in an
// expression in the originating container.
//
// test#VarSet.Variable -> test#VarSet001.Variable where
// test#VarSet.Variable2 = Variable -> test#VarSet.Variable2 = VarSet001.Variable
// and back and back again.
TEST_F(MoveProperty, redoExpressionOriginatingContainer)
{
    testRedoMovePropertyExpression(varSet1Doc1, varSet2Doc1, "VarSet001.Variable", "Variable");
}

// Tests whether we can undo and redo a move of a property that is used in an expression
// in the target container.
//
// test#VarSet.Variable -> test#VarSet001.Variable where
// test#VarSet001.Variable2 = VarSet.Variable -> test#VarSet001.Variable2 = Variable
// and back and back again.
TEST_F(MoveProperty, redoExpressionTargetContainer)
{
    testRedoMovePropertyExpression(varSet2Doc1, varSet2Doc1, "Variable", "VarSet.Variable");
}

// Tests whether we can undo and redo a move of a property that is used in an
// expression in the originating container.
//
// test#VarSet.Variable -> test1#VarSet.Variable where
// test#VarSet.Variable2 = Variable -> test#VarSet.Variable2 = test1#VarSet.Variable
// and back and back again.
TEST_F(MoveProperty, redoExpressionOriginatingContainerOtherDoc)
{
    testRedoMovePropertyExpression(varSet1Doc1, varSetDoc2, "test1#VarSet.Variable", "Variable");
}

// Tests whether we can undo and redo a move of a property that is used in an
// expression in the target container.
//
// test#VarSet.Variable -> test1#VarSet.Variable where
// test1#VarSet.Variable2 = test#VarSet.Variable -> test1#VarSet.Variable2 = Variable
// and back and back again
TEST_F(MoveProperty, redoExpressionTargetContainerOtherDoc)
{
    testRedoMovePropertyExpression(varSetDoc2, varSetDoc2, "Variable", "test#VarSet.Variable");
}

namespace
{
// Restores a Proxy property that names module.cls; true if an instance was created
bool restoresPythonClass(const std::string& module, const std::string& cls)
{
    std::string xml = "<?xml version='1.0' encoding='utf-8'?>\n"
                      "<Property name='Proxy' type='App::PropertyPythonObject'>\n"
                      "<Python value=\"e30=\" encoded=\"yes\" module=\""
        + module + "\" class=\"" + cls + "\"/>\n</Property>\n";
    std::stringstream data(xml);
    Base::XMLReader reader("Document.xml", data);
    App::PropertyPythonObject prop;
    prop.Restore(reader);
    Base::PyGILStateLocker lock;
    return !prop.getValue().isNone();
}
}  // namespace

// OUR-KG-11: a crafted file must not instantiate classes of already loaded stdlib modules
TEST(PropertyPythonObjectRestore, refusesStandardLibraryClass)
{
    tests::initApplication();
    Base::Interpreter().runString(
        "import sys, types, json.decoder\n"
        "_m = types.ModuleType('fcRestoreProbe')\n"
        "exec('class P:\\n    pass\\n', _m.__dict__)\n"
        "sys.modules['fcRestoreProbe'] = _m\n"
    );
    EXPECT_FALSE(restoresPythonClass("fcRestoreProbe", "P"));
    EXPECT_FALSE(restoresPythonClass("json.decoder", "JSONDecoder"));
    EXPECT_FALSE(restoresPythonClass("json", "JSONDecoder"));
}

// OUR-KG-11: an already loaded module is trusted only if it lives in a FreeCAD Mod folder
TEST(PropertyPythonObjectRestore, loadedModuleMustLiveInFreeCADFolder)
{
    tests::initApplication();
    Base::Interpreter().runString(
        "import sys, os, tempfile, importlib, FreeCAD\n"
        "_kd = os.path.realpath(tempfile.mkdtemp())\n"
        "for _n in ('fcsitemod', 'fcmodmod'):\n"
        "    os.makedirs(os.path.join(_kd, _n))\n"
        "    open(os.path.join(_kd, _n, _n + '.py'), 'w').write('class P:\\n    pass\\n')\n"
        "    sys.path.insert(0, os.path.join(_kd, _n))\n"
        "    importlib.import_module(_n)\n"
        "FreeCAD.__ModDirs__.append(os.path.join(_kd, 'fcmodmod'))\n"
        "import __main__\n"
        "exec('class FcMainProbe:\\n    pass\\n', __main__.__dict__)\n"
    );
    EXPECT_FALSE(restoresPythonClass("fcsitemod", "P"));
    EXPECT_TRUE(restoresPythonClass("fcmodmod", "P"));
    EXPECT_TRUE(restoresPythonClass("__main__", "FcMainProbe"));
    Base::Interpreter().runString(
        "import shutil\n"
        "FreeCAD.__ModDirs__.remove(os.path.join(_kd, 'fcmodmod'))\n"
        "for _n in ('fcsitemod', 'fcmodmod'):\n"
        "    sys.path.remove(os.path.join(_kd, _n))\n"
        "    sys.modules.pop(_n, None)\n"
        "shutil.rmtree(_kd)\n"
    );
}

// PIT-P0110: checking "pkg.sub" must not run pkg/__init__.py of a package outside FreeCAD
TEST(PropertyPythonObjectRestore, doesNotImportUnknownParentPackage)
{
    tests::initApplication();
    Base::Interpreter().runString(
        "import sys, os, tempfile, builtins\n"
        "_d = tempfile.mkdtemp()\n"
        "os.makedirs(os.path.join(_d, 'fcprobepkg'))\n"
        "open(os.path.join(_d, 'fcprobepkg', '__init__.py'), 'w').write("
        "'import builtins\\nbuiltins.FC_PROBE_IMPORTED = True\\n')\n"
        "open(os.path.join(_d, 'fcprobepkg', 'sub.py'), 'w').write('class P:\\n    pass\\n')\n"
        "sys.path.insert(0, _d)\n"
    );
    EXPECT_FALSE(restoresPythonClass("fcprobepkg.sub", "P"));
    Py::Object imported = Base::Interpreter().runStringObject(
        "hasattr(__import__('builtins'), 'FC_PROBE_IMPORTED')"
    );
    Base::Interpreter()
        .runString("import shutil\nsys.path.remove(_d)\nshutil.rmtree(_d)\nsys.modules.pop('fcprobepkg', None)\n");
    Base::PyGILStateLocker lock;
    EXPECT_FALSE(imported.isTrue());
}

// PIT-P0106: an expression cannot turn a Length into a time; a generic Quantity takes its unit
TEST(PropertyQuantityExpression, typedPropertyKeepsItsUnit)
{
    tests::initApplication();
    Base::Interpreter().runString(
        "import FreeCAD\n"
        "_ud = FreeCAD.newDocument('UnitExpr')\n"
        "_uo = _ud.addObject('App::FeaturePython', 'F')\n"
        "_uo.addProperty('App::PropertyLength', 'L')\n"
        "_uo.setExpression('L', '5 s')\n"
        "_ug = _ud.addObject('App::FeaturePython', 'G')\n"
        "_ug.addProperty('App::PropertyQuantity', 'Q')\n"
        "_ug.setExpression('Q', '5 s')\n"
        "_ud.recompute()\n"
        "_uresult = (_uo.L.Unit == FreeCAD.Units.Unit('mm'), _ug.Q.Unit == "
        "FreeCAD.Units.Unit('s'))\n"
        "FreeCAD.closeDocument(_ud.Name)\n"
    );
    Base::PyGILStateLocker lock;
    Py::Object result = Base::Interpreter().runStringObject("_uresult");
    Py::Tuple flags(result);
    EXPECT_TRUE(flags[0].isTrue());
    EXPECT_TRUE(flags[1].isTrue());
}

// PIT-P0104: the placement of an App::Origin cannot be changed from Python
TEST(OriginPlacement, cannotBeSetFromPython)
{
    tests::initApplication();
    Base::Interpreter().runString(
        "import FreeCAD\n"
        "_od = FreeCAD.newDocument('OriginLock')\n"
        "_op = _od.addObject('App::Part', 'Part')\n"
        "try:\n"
        "    _op.Origin.Placement = FreeCAD.Placement(FreeCAD.Vector(5, 0, 0), "
        "FreeCAD.Rotation())\n"
        "except AttributeError:\n"
        "    pass\n"
        "_oresult = _op.Origin.Placement.isIdentity()\n"
        "FreeCAD.closeDocument(_od.Name)\n"
    );
    Base::PyGILStateLocker lock;
    EXPECT_TRUE(Base::Interpreter().runStringObject("_oresult").isTrue());
}

// PIT-P0112: a (file object, name) tuple is accepted by PropertyFileIncluded
TEST(PropertyFileIncludedPython, tupleWithFileObject)
{
    tests::initApplication();
    Base::Interpreter().runString(
        "import FreeCAD, os, tempfile\n"
        "_fd = FreeCAD.newDocument('FileTuple')\n"
        "_fo = _fd.addObject('App::FeaturePython', 'F')\n"
        "_fo.addProperty('App::PropertyFileIncluded', 'File')\n"
        "_fh, _fp = tempfile.mkstemp(suffix='.txt')\n"
        "os.write(_fh, b'data')\n"
        "os.close(_fh)\n"
        "try:\n"
        "    with open(_fp) as _ff:\n"
        "        _fo.File = (_ff, 'renamed.txt')\n"
        "    _fresult = os.path.basename(_fo.File) == 'renamed.txt'\n"
        "except TypeError:\n"
        "    _fresult = False\n"
        "os.remove(_fp)\n"
        "FreeCAD.closeDocument(_fd.Name)\n"
    );
    Base::PyGILStateLocker lock;
    EXPECT_TRUE(Base::Interpreter().runStringObject("_fresult").isTrue());
}

// PIT-P0113: an unconstrained quantity has no lower bound (not the smallest positive double)
TEST(PropertyQuantityConstraint, unconstrainedMinimumIsLowest)
{
    App::PropertyQuantityConstraint prop;
    EXPECT_EQ(prop.getMinimum(), std::numeric_limits<double>::lowest());
    EXPECT_EQ(prop.getMaximum(), std::numeric_limits<double>::max());
}

// GH-21972: setting the axis one component at a time may pass through the null axis
TEST(PropertyPlacementAxis, componentsThroughNullAxis)
{
    tests::initApplication();
    auto* doc = App::GetApplication().newDocument("NullAxis");
    auto* obj = doc->addObject("App::VarSet", "Vars");
    auto* prop = static_cast<App::PropertyPlacement*>(
        obj->addDynamicProperty("App::PropertyPlacement", "Pl")
    );
    prop->setValue(Base::Placement(Base::Vector3d(), Base::Rotation(Base::Vector3d(1, 0, 0), 1.0)));
    auto setAxis = [&](const char* comp, double value) {
        std::string text = std::string("Pl.Rotation.Axis.") + comp;
        prop->setPathValue(App::ObjectIdentifier::parse(obj, text), App::any(value));
    };
    setAxis("x", 0.0);
    setAxis("z", 1.0);
    Base::Vector3d axis;
    double angle {};
    prop->getValue().getRotation().getValue(axis, angle);
    EXPECT_TRUE(axis.IsEqual(Base::Vector3d(0, 0, 1), 1e-12));
    EXPECT_DOUBLE_EQ(angle, 1.0);

    // a null raw axis is saved as the axis in use
    setAxis("z", 0.0);
    Base::StringWriter writer;
    prop->Save(writer);
    std::stringstream data(
        "<?xml version='1.0' encoding='utf-8'?>\n<Property name='Pl' "
        "type='App::PropertyPlacement'>\n"
        + writer.getString() + "</Property>\n"
    );
    Base::XMLReader reader("Document.xml", data);
    App::PropertyPlacement restored;
    restored.Restore(reader);
    EXPECT_TRUE(restored.getValue().getRotation().isSame(prop->getValue().getRotation(), 1e-6));
    App::GetApplication().closeDocument(doc->getName());
}

// PIT-P0122: a value change and a rename of one property in one transaction undo together
TEST(PropertyRenameUndo, changeAndRenameInOneTransaction)
{
    tests::initApplication();
    Base::Interpreter().runString(
        "import FreeCAD\n"
        "_d = FreeCAD.newDocument('RenameUndo')\n"
        "_d.UndoMode = 1\n"
        "_v = _d.addObject('App::VarSet', 'V')\n"
        "_v.addProperty('App::PropertyFloat', 'A')\n"
        "_v.A = 1.0\n"
        "_d.openTransaction('change+rename')\n"
        "_v.A = 2.0\n"
        "_v.renameProperty('A', 'B')\n"
        "_d.commitTransaction()\n"
        "_d.undo()\n"
        "_r1 = getattr(_v, 'A', None) == 1.0 and not hasattr(_v, 'B')\n"
        "_d.redo()\n"
        "_r2 = getattr(_v, 'B', None) == 2.0\n"
        "_d.openTransaction('rename+change')\n"
        "_v.renameProperty('B', 'C')\n"
        "_v.C = 3.0\n"
        "_d.commitTransaction()\n"
        "_d.undo()\n"
        "_r3 = getattr(_v, 'B', None) == 2.0 and not hasattr(_v, 'C')\n"
        "_d.redo()\n"
        "_r4 = getattr(_v, 'C', None) == 3.0\n"
        "_result = (_r1, _r2, _r3, _r4) == (True, True, True, True)\n"
        "FreeCAD.closeDocument(_d.Name)\n"
    );
    Base::PyGILStateLocker lock;
    EXPECT_TRUE(Base::Interpreter().runStringObject("_result").isTrue());
}

// GH-26889: a Fillet keeps its Pad edge when a Pocket is inserted before it, although the Pocket
// stores that edge under a hashed name ('#18;:H..,E') that only de-hashes to the Pad's name
TEST(ElementReference, followsHashedNameOfInsertedFeature)
{
    tests::initApplication();
    Base::Interpreter().runString(
        "import FreeCAD, Part, PartDesign, Sketcher\n"
        "_d = FreeCAD.newDocument('InsertBeforeFillet')\n"
        "_b = _d.addObject('PartDesign::Body', 'Body')\n"
        "_s = _b.newObject('Sketcher::SketchObject', 'S')\n"
        "_p = [(0, 0), (20, 0), (20, 20), (0, 20)]\n"
        "for i in range(4):\n"
        "    _s.addGeometry(Part.LineSegment(FreeCAD.Vector(*_p[i], 0), "
        "FreeCAD.Vector(*_p[(i + 1) % 4], 0)))\n"
        "for i in range(4):\n"
        "    _s.addConstraint(Sketcher.Constraint('Coincident', i, 2, (i + 1) % 4, 1))\n"
        "_d.recompute()\n"
        "_pad = _b.newObject('PartDesign::Pad', 'Pad')\n"
        "_pad.Profile = _s\n"
        "_pad.Length = 20\n"
        "_d.recompute()\n"
        "_ve = [i + 1 for i, e in enumerate(_pad.Shape.Edges) "
        "if abs(e.Vertexes[0].Z - e.Vertexes[1].Z) > 1e-6][0]\n"
        "_fil = _b.newObject('PartDesign::Fillet', 'Fillet')\n"
        "_fil.Base = (_pad, ['Edge%d' % _ve])\n"
        "_fil.Radius = 3\n"
        "_d.recompute()\n"
        "_b.Tip = _pad\n"
        "_top = [i + 1 for i, f in enumerate(_pad.Shape.Faces) "
        "if abs(f.CenterOfMass.z - 20) < 1e-6][0]\n"
        "_s2 = _b.newObject('Sketcher::SketchObject', 'S2')\n"
        "_s2.AttachmentSupport = [(_pad, 'Face%d' % _top)]\n"
        "_s2.MapMode = 'FlatFace'\n"
        "_s2.addGeometry(Part.Circle(FreeCAD.Vector(10, 10, 0), FreeCAD.Vector(0, 0, 1), 3))\n"
        "_d.recompute()\n"
        "_po = _b.newObject('PartDesign::Pocket', 'Pocket')\n"
        "_po.Profile = _s2\n"
        "_po.Length = 5\n"
        "_d.recompute()\n"
        "_cut = 20 * 20 * 20 - 3.141592653589793 * 9 * 5 - (9 - 3.141592653589793 * 9 / 4) * 20\n"
        "_result = _fil.isValid() and _fil.BaseFeature == _po "
        "and abs(_fil.Shape.Volume - _cut) < 1e-3\n"
        "FreeCAD.closeDocument(_d.Name)\n"
    );
    Base::PyGILStateLocker lock;
    EXPECT_TRUE(Base::Interpreter().runStringObject("_result").isTrue());
}

// GH-27709: the same when the binder-like feature's shape carries the document's StringHasher,
// so that the names with and without the offset share no text until they are de-hashed
TEST(ElementReference, followsOffsetPostfixOfHashedNames)
{
    tests::initApplication();
    Base::Interpreter().runString(
        "import FreeCAD, Part, Sketcher\n"
        "_d = FreeCAD.newDocument('HashedOffset')\n"
        "_sk = _d.addObject('Sketcher::SketchObject', 'Sketch')\n"
        "_p = [(0, 0), (20, 0), (20, 10), (0, 10)]\n"
        "for i in range(4):\n"
        "    _sk.addGeometry(Part.LineSegment(FreeCAD.Vector(*_p[i], 0), "
        "FreeCAD.Vector(*_p[(i + 1) % 4], 0)))\n"
        "for i in range(4):\n"
        "    _sk.addConstraint(Sketcher.Constraint('Coincident', i, 2, (i + 1) % 4, 1))\n"
        "_d.recompute()\n"
        "_mid = _d.addObject('Part::Feature', 'Mid')\n"
        "_mid.Shape = _sk.Shape\n"
        "class _Fake:\n"
        "    def __init__(self, o):\n"
        "        o.Proxy = self\n"
        "        o.addProperty('App::PropertyLink', 'Src')\n"
        "        o.addProperty('App::PropertyFloat', 'Offset')\n"
        "    def execute(self, o):\n"
        "        s = o.Src.Shape.copy()\n"
        "        if o.Offset != 0:\n"
        "            s = s.makeOffset2D(o.Offset, join=0)\n"
        "        s.Tag = o.ID\n"
        "        o.Shape = s\n"
        "_bi = _d.addObject('Part::FeaturePython', 'Binder')\n"
        "_Fake(_bi)\n"
        "_bi.Src = _mid\n"
        "_d.recompute()\n"
        "_hashed = _bi.Shape.Hasher is not None "
        "and _bi.Shape.ElementReverseMap['Edge1'].startswith('#')\n"
        "_s1 = _d.addObject('Sketcher::SketchObject', 'Sketch001')\n"
        "_e = [i + 1 for i, ed in enumerate(_bi.Shape.Edges) if ed.BoundBox.YLength < 1e-9 "
        "and ed.BoundBox.YMax < 0.5][0]\n"
        "_s1.addExternal(_bi.Name, 'Edge%d' % _e)\n"
        "_d.recompute()\n"
        "_ys = []\n"
        "for _off in (1.0, 2.0, 0.0, 1.0):\n"
        "    _bi.Offset = _off\n"
        "    _d.recompute()\n"
        "    _ys.append(round(_s1.ExternalGeo[2].StartPoint.y, 6) if _s1.ExternalGeometry "
        "else None)\n"
        "_result = _hashed and _ys == [-1.0, -2.0, 0.0, -1.0]\n"
        "FreeCAD.closeDocument(_d.Name)\n"
    );
    Base::PyGILStateLocker lock;
    EXPECT_TRUE(Base::Interpreter().runStringObject("_result").isTrue());
}

// GH-27709: the same when the feature hands its source shape on unchanged at offset 0, so that
// name only carries the feature's own tag postfix (';:H<tag>,E') and the offset name does not
TEST(ElementReference, followsOffsetPostfixOfPassedThroughShape)
{
    tests::initApplication();
    Base::Interpreter().runString(
        "import FreeCAD, Part, Sketcher\n"
        "_d = FreeCAD.newDocument('PassedThroughOffset')\n"
        "_sk = _d.addObject('Sketcher::SketchObject', 'Sketch')\n"
        "_p = [(0, 0), (20, 0), (20, 10), (0, 10)]\n"
        "for i in range(4):\n"
        "    _sk.addGeometry(Part.LineSegment(FreeCAD.Vector(*_p[i], 0), "
        "FreeCAD.Vector(*_p[(i + 1) % 4], 0)))\n"
        "for i in range(4):\n"
        "    _sk.addConstraint(Sketcher.Constraint('Coincident', i, 2, (i + 1) % 4, 1))\n"
        "_d.recompute()\n"
        "class _Fake:\n"
        "    def __init__(self, o):\n"
        "        o.Proxy = self\n"
        "        o.addProperty('App::PropertyLink', 'Src')\n"
        "        o.addProperty('App::PropertyFloat', 'Offset')\n"
        "    def execute(self, o):\n"
        "        s = o.Src.Shape\n"
        "        o.Shape = s if o.Offset == 0 else s.makeOffset2D(o.Offset, join=0)\n"
        "_bi = _d.addObject('Part::FeaturePython', 'Binder')\n"
        "_Fake(_bi)\n"
        "_bi.Src = _sk\n"
        "_d.recompute()\n"
        "_s1 = _d.addObject('Sketcher::SketchObject', 'Sketch001')\n"
        "_e = [i + 1 for i, ed in enumerate(_bi.Shape.Edges) if ed.BoundBox.YLength < 1e-9 "
        "and ed.BoundBox.YMax < 0.5][0]\n"
        "_s1.addExternal(_bi.Name, 'Edge%d' % _e)\n"
        "_d.recompute()\n"
        "_ys = []\n"
        "for _off in (1.0, 2.0, 0.0, 1.0):\n"
        "    _bi.Offset = _off\n"
        "    _d.recompute()\n"
        "    _ys.append(round(_s1.ExternalGeo[2].StartPoint.y, 6) if _s1.ExternalGeometry "
        "else None)\n"
        "_result = _ys == [-1.0, -2.0, 0.0, -1.0]\n"
        "FreeCAD.closeDocument(_d.Name)\n"
    );
    Base::PyGILStateLocker lock;
    EXPECT_TRUE(Base::Interpreter().runStringObject("_result").isTrue());
}

// GH-23452: the top edges of a pad (';:U;XTR') are not the profile edges with a postfix: when a
// taper renames them, a sketch's references must not be rewritten to the bottom edges
TEST(ElementReference, upperEdgeIsNotARenamedProfileEdge)
{
    tests::initApplication();
    Base::Interpreter().runString(
        "import FreeCAD, Part, PartDesign, Sketcher\n"
        "_d = FreeCAD.newDocument('TaperTopEdges')\n"
        "_b = _d.addObject('PartDesign::Body', 'Body')\n"
        "_s = _b.newObject('Sketcher::SketchObject', 'Sk')\n"
        "_p = [(0, 0), (40, 0), (40, 20), (0, 20)]\n"
        "for i in range(4):\n"
        "    _s.addGeometry(Part.LineSegment(FreeCAD.Vector(*_p[i], 0), "
        "FreeCAD.Vector(*_p[(i + 1) % 4], 0)))\n"
        "_d.recompute()\n"
        "_pad = _b.newObject('PartDesign::Pad', 'Pad')\n"
        "_pad.Profile = _s\n"
        "_pad.Length = 10\n"
        "_d.recompute()\n"
        "_top = [i + 1 for i, f in enumerate(_pad.Shape.Faces) "
        "if abs(f.CenterOfMass.z - 10) < 1e-6][0]\n"
        "_s2 = _b.newObject('Sketcher::SketchObject', 'Sk2')\n"
        "_s2.AttachmentSupport = [(_pad, 'Face%d' % _top)]\n"
        "_s2.MapMode = 'FlatFace'\n"
        "_d.recompute()\n"
        "for i, e in enumerate(_pad.Shape.Edges):\n"
        "    if abs(e.CenterOfMass.z - 10) < 1e-6:\n"
        "        _s2.addExternal(_pad.Name, 'Edge%d' % (i + 1))\n"
        "_d.recompute()\n"
        "_ref0 = _s2.ExternalGeometry\n"
        "_pad.TaperAngle = 10\n"
        "_d.recompute()\n"
        "_low = {'Edge%d' % (i + 1) for i, e in enumerate(_pad.Shape.Edges) "
        "if abs(e.CenterOfMass.z) < 1e-6}\n"
        "_r10 = not any(n in _low for o, subs in _s2.ExternalGeometry for n in subs)\n"
        "_pad.TaperAngle = 0\n"
        "_d.recompute()\n"
        "_result = _r10 and len(_ref0) > 0 and _s2.ExternalGeometry == _ref0\n"
        "FreeCAD.closeDocument(_d.Name)\n"
    );
    Base::PyGILStateLocker lock;
    EXPECT_TRUE(Base::Interpreter().runStringObject("_result").isTrue());
}

// GH-24530: a face named after a refine merge is found again when the merge partner is buried
TEST(ElementReference, mergedFaceFollowsItsRemainingSource)
{
    tests::initApplication();
    Base::Interpreter().runString(
        "import FreeCAD, Part, PartDesign, Sketcher\n"
        "_d = FreeCAD.newDocument('MergedTopFace')\n"
        "_b = _d.addObject('PartDesign::Body', 'Body')\n"
        "def _sketch(name, support, a, b):\n"
        "    sk = _b.newObject('Sketcher::SketchObject', name)\n"
        "    sk.AttachmentSupport = support\n"
        "    sk.MapMode = 'FlatFace'\n"
        "    p = [(a, a), (b, a), (b, b), (a, b)]\n"
        "    for i in range(4):\n"
        "        sk.addGeometry(Part.LineSegment(FreeCAD.Vector(*p[i], 0), "
        "FreeCAD.Vector(*p[(i + 1) % 4], 0)))\n"
        "    _d.recompute()\n"
        "    return sk\n"
        "def _top(pad, z):\n"
        "    return ['Face%d' % (i + 1) for i, f in enumerate(pad.Shape.Faces) "
        "if abs(f.CenterOfMass.z - z) < 1e-6]\n"
        "_xy = [(_d.getObject('XY_Plane'), '')]\n"
        "_pad = _b.newObject('PartDesign::Pad', 'Pad')\n"
        "_pad.Profile = _sketch('Sk', _xy, 0, 40)\n"
        "_pad.Length = 10\n"
        "_d.recompute()\n"
        "_pad2 = _b.newObject('PartDesign::Pad', 'Pad001')\n"
        "_pad2.Profile = _sketch('Sk2', _xy, 10, 30)\n"
        "_pad2.Length = 20\n"
        "_pad2.Midplane = True\n"
        "_d.recompute()\n"
        "_s3 = _sketch('Sk3', [(_pad2, _top(_pad2, 10)[0])], 32, 36)\n"
        "_pad.Length = 15\n"
        "_d.recompute()\n"
        "_result = _s3.AttachmentSupport[0][1] == tuple(_top(_pad2, 15)) "
        "and _s3.isValid() and abs(_s3.Placement.Base.z - 15) < 1e-6\n"
        "FreeCAD.closeDocument(_d.Name)\n"
    );
    Base::PyGILStateLocker lock;
    EXPECT_TRUE(Base::Interpreter().runStringObject("_result").isTrue());
}

// OUR-LINK-REBIND-01: a reference to a deleted face stays missing instead of moving to the
// same-numbered face of another source
TEST(ElementReference, deletedFaceIsNotRescuedFromAnotherSource)
{
    tests::initApplication();
    Base::Interpreter().runString(
        "import FreeCAD, Part\n"
        "from BOPTools import SplitFeatures\n"
        "_d = FreeCAD.newDocument('DeletedFace')\n"
        "_a = _d.addObject('Part::Box', 'A')\n"
        "_bx = _d.addObject('Part::Box', 'B')\n"
        "_bx.Placement.Base = FreeCAD.Vector(5, 0, 0)\n"
        "_c = []\n"
        "for _y in (3, 7):\n"
        "    _cy = _d.addObject('Part::Cylinder', 'C')\n"
        "    _cy.Radius = 1\n"
        "    _cy.Placement.Base = FreeCAD.Vector(12, _y, 0)\n"
        "    _c.append(_cy)\n"
        "_holes = _d.addObject('Part::Compound', 'Holes')\n"
        "_holes.Links = _c\n"
        "_cut = _d.addObject('Part::Cut', 'Cut')\n"
        "_cut.Base = _bx\n"
        "_cut.Tool = _holes\n"
        "_bf = SplitFeatures.makeBooleanFragments('BF')\n"
        "_bf.Objects = [_a, _cut]\n"
        "_d.recompute()\n"
        "_n = len(_bf.Shape.Faces)\n"
        "_ref = _d.addObject('App::FeaturePython', 'Ref')\n"
        "_ref.addProperty('App::PropertyLinkSub', 'Reference')\n"
        "_ref.Reference = (_bf, 'Face%d' % _n)\n"
        "_holes.Links = _c[:1]\n"
        "_d.recompute()\n"
        "_result = _ref.Reference[1][0].startswith('?')\n"
        "FreeCAD.closeDocument(_d.Name)\n"
    );
    Base::PyGILStateLocker lock;
    EXPECT_TRUE(Base::Interpreter().runStringObject("_result").isTrue());
}

// GH-23339, GH-27709: a sketch's external edge from a binder follows the binder's Offset turning
// on and off, although the edge names gain or lose the offset postfix
TEST(ElementReference, followsBinderOffsetPostfix)
{
    tests::initApplication();
    Base::Interpreter().runString(
        "import FreeCAD, Part, PartDesign, Sketcher\n"
        "_d = FreeCAD.newDocument('BinderOffset')\n"
        "_b0 = _d.addObject('PartDesign::Body', 'Body')\n"
        "_sk = _b0.newObject('Sketcher::SketchObject', 'Sketch')\n"
        "_p = [(0, 0), (20, 0), (20, 10), (0, 10)]\n"
        "for i in range(4):\n"
        "    _sk.addGeometry(Part.LineSegment(FreeCAD.Vector(*_p[i], 0), "
        "FreeCAD.Vector(*_p[(i + 1) % 4], 0)))\n"
        "_d.recompute()\n"
        "_b1 = _d.addObject('PartDesign::Body', 'Body001')\n"
        "_bi = _b1.newObject('PartDesign::SubShapeBinder', 'Binder')\n"
        "_bi.Support = [(_sk, '')]\n"
        "_bi.OffsetJoinType = 'Tangent'\n"
        "_d.recompute()\n"
        "_s1 = _b1.newObject('Sketcher::SketchObject', 'Sketch001')\n"
        "_d.recompute()\n"
        "_e = [i + 1 for i, ed in enumerate(_bi.Shape.Edges) if ed.BoundBox.YLength < 1e-9 "
        "and ed.BoundBox.YMax < 0.5][0]\n"
        "_s1.addExternal(_bi.Name, 'Edge%d' % _e)\n"
        "_d.recompute()\n"
        "_ys = []\n"
        "for _off in (1.0, 2.0, 0.0, 1.0):\n"
        "    _bi.Offset = _off\n"
        "    _d.recompute()\n"
        "    _ys.append(round(_s1.ExternalGeo[2].StartPoint.y, 6))\n"
        "_result = _ys == [-1.0, -2.0, 0.0, -1.0]\n"
        "FreeCAD.closeDocument(_d.Name)\n"
    );
    Base::PyGILStateLocker lock;
    EXPECT_TRUE(Base::Interpreter().runStringObject("_result").isTrue());
}
