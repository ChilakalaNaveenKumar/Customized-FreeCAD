// SPDX-License-Identifier: LGPL-2.1-or-later

#include <QTest>

#include <App/Application.h>
#include <App/Document.h>
#include <App/Expression.h>
#include <App/ObjectIdentifier.h>
#include <App/PropertyStandard.h>
#include <App/VarSet.h>
#include <Gui/Application.h>
#include <Gui/Widgets.h>

#include "src/App/InitApplication.h"

class testExpLineEdit: public QObject
{
    Q_OBJECT

public:
    testExpLineEdit()
    {
        tests::initApplication();
        if (!Gui::Application::Instance) {
            new Gui::Application(false);
        }
    }

private Q_SLOTS:
    void init()
    {
        docName = App::GetApplication().getUniqueDocumentName("test");
        doc = App::GetApplication().newDocument(docName.c_str(), "testUser");
        varSet = doc->addObject<App::VarSet>("VarSet");
        varSet->addDynamicProperty("App::PropertyString", "Text");
        App::ObjectIdentifier path(*varSet->getPropertyByName("Text"));
        varSet->setExpression(path, App::Expression::parse(varSet, "<<abc>>"));
        doc->recompute();
    }

    void cleanup()
    {
        App::GetApplication().closeDocument(docName.c_str());
    }

    // GH-32602: double-click on a bound text field, then apply without typing:
    // the expression stays, as it does for numeric fields
    void test_UntouchedDoubleClickKeepsExpression()  // NOLINT
    {
        Gui::ExpLineEdit edit(nullptr, true);
        edit.bind(App::ObjectIdentifier(*varSet->getPropertyByName("Text")));
        edit.show();
        QVERIFY(QTest::qWaitForWindowExposed(&edit));
        QVERIFY(edit.hasExpression());

        QTest::mouseDClick(&edit, Qt::LeftButton);
        QVERIFY(!edit.hasExpression());  // stashed while editing

        edit.apply("App.getDocument('" + docName + "').VarSet.Text");
        App::ObjectIdentifier path(*varSet->getPropertyByName("Text"));
        QVERIFY2(varSet->getExpression(path).expression, "expression lost");
    }

private:
    std::string docName;
    App::Document* doc {};
    App::VarSet* varSet {};
};

QTEST_MAIN(testExpLineEdit)

#include "ExpLineEdit.moc"
