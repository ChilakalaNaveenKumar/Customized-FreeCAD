// SPDX-License-Identifier: LGPL-2.1-or-later

#include <memory>
#include <QDebug>
#include <QDoubleSpinBox>
#include <QLineEdit>
#include <QTemporaryDir>
#include <QtTest/QTest>

#include <App/Application.h>
#include <App/Document.h>
#include <App/DocumentObject.h>
#include <App/PropertyLinks.h>
#include <App/PropertyUnits.h>
#include <Base/Quantity.h>

#include "Gui/QuantitySpinBox.h"
#include "Gui/propertyeditor/PropertyItem.h"
#include <src/App/InitApplication.h>
#include <src/LocaleTestHelpers.h>

// NOLINTBEGIN(readability-magic-numbers)

class MockPropertyItem final: public Gui::PropertyEditor::PropertyItem
{
public:
    MockPropertyItem() = default;

    void setTestValue(const QVariant& v)
    {
        testValue = v;
    }
    QVariant lastSetValue() const
    {
        return storedSetValue;
    }

protected:
    QVariant value(const App::Property* /*prop*/) const override
    {
        return testValue;
    }
    void setValue(const QVariant& v) override
    {
        storedSetValue = v;
    }

private:
    QVariant testValue;
    QVariant storedSetValue;
};

class TestPropertyUnitItem final: public Gui::PropertyEditor::PropertyUnitItem
{
public:
    TestPropertyUnitItem()
        : PropertyUnitItem()
    {}
};

class testPropertyItem: public QObject
{
    Q_OBJECT

public:
    testPropertyItem()
    {
        tests::initApplication();
        item.reset(new MockPropertyItem());
    }

private Q_SLOTS:

    void init()
    {}

    void cleanup()
    {}

    // PIT-P0304: the float editor must not clamp values to the int range
    void test_floatEditorKeepsValuesBeyondIntRange()  // NOLINT
    {
        std::unique_ptr<Gui::PropertyEditor::PropertyFloatItem> floatItem(
            static_cast<Gui::PropertyEditor::PropertyFloatItem*>(
                Gui::PropertyEditor::PropertyFloatItem::create()
            )
        );
        QDoubleSpinBox editor;
        floatItem->setEditorData(&editor, QVariant(5.0e9));
        QCOMPARE(editor.value(), 5.0e9);
        floatItem->setEditorData(&editor, QVariant(-5.0e9));
        QCOMPARE(editor.value(), -5.0e9);
    }

    // GH-20046: an external link whose file is missing still shows its stored target
    void test_missingExternalLinkShowsStoredTarget()  // NOLINT
    {
        auto doc = App::GetApplication().newDocument("GH20046");
        auto obj = doc->addObject("App::DocumentObjectGroup", "Owner");
        auto prop = freecad_cast<App::PropertyXLink*>(
            obj->addDynamicProperty("App::PropertyXLink", "Ext")
        );
        QVERIFY(prop);
        QTemporaryDir dir;
        doc->saveAs(dir.filePath(QStringLiteral("Main.FCStd")).toUtf8().constData());
        try {
            prop->setValue(std::string("/nonexistent/gh20046/one.FCStd"), std::string("Body"), {});
        }
        catch (const Base::Exception& e) {
            QFAIL(e.what());
        }
        QVERIFY(!prop->getValue());
        std::unique_ptr<Gui::PropertyEditor::PropertyLinkItem> linkItem(
            static_cast<Gui::PropertyEditor::PropertyLinkItem*>(
                Gui::PropertyEditor::PropertyLinkItem::create()
            )
        );
        linkItem->setPropertyData({prop});
        Gui::PropertyEditor::PropertyItem* base = linkItem.get();  // data() is public there
        const QString text = base->data(1, Qt::DisplayRole).toString();
        QVERIFY2(text.contains(QLatin1String("Body")), qPrintable(text));
        QVERIFY2(text.contains(QLatin1String("one.FCStd")), qPrintable(text));
        QCOMPARE(base->data(1, Qt::ForegroundRole).value<QColor>(), QColor(0xff, 0, 0));
        linkItem.reset();
        App::GetApplication().closeDocument(doc->getName());
    }

    void test_camelCaseSplitsTwoWords()  // NOLINT
    {
        item->setPropertyName(QLatin1String("CamelCase"));
        QCOMPARE(item->propertyName(), QLatin1String("CamelCase"));
        QCOMPARE(item->data(0, Qt::DisplayRole).toString(), QLatin1String("Camel Case"));
    }

    void test_camelCaseSplitsThreeWords()  // NOLINT
    {
        item->setPropertyName(QLatin1String("ThreeWordProperty"));
        QCOMPARE(item->data(0, Qt::DisplayRole).toString(), QLatin1String("Three Word Property"));
    }

    void test_digitBeforeUppercaseNotSplit()  // NOLINT
    {
        item->setPropertyName(QLatin1String("View3D"));
        QCOMPARE(item->data(0, Qt::DisplayRole).toString(), QLatin1String("View3D"));
    }

    void test_camelCaseSplitButNotDigit()  // NOLINT
    {
        item->setPropertyName(QLatin1String("MyView3D"));
        QCOMPARE(item->data(0, Qt::DisplayRole).toString(), QLatin1String("My View3D"));
    }

    void test_consecutiveUppercaseNotSplit()  // NOLINT
    {
        item->setPropertyName(QLatin1String("MyABC"));
        QCOMPARE(item->data(0, Qt::DisplayRole).toString(), QLatin1String("My ABC"));
    }

    void test_notCleverEnoughToSplitConsecutiveCaps()  // NOLINT
    {
        item->setPropertyName(QLatin1String("MyABCOfDoom"));
        QCOMPARE(item->data(0, Qt::DisplayRole).toString(), QLatin1String("My ABCOf Doom"));
    }

    void test_underscoresArentTheSameAsSpaces()  // NOLINT
    {
        item->setPropertyName(QLatin1String("Box_Length"));
        QCOMPARE(item->data(0, Qt::DisplayRole).toString(), QLatin1String("Box_Length"));
    }

    void test_quantityEditorUsesItsWidgetLocale()  // NOLINT
    {
        tests::ScopedLocaleEnvironment localeState {
            {.qtLocale = "da_DK", .formattingLocale = "de_DE", .icuLocale = "fr_FR"}
        };

        TestPropertyUnitItem unitItem;
        QWidget parent;
        auto* editor = unitItem.createEditor(&parent, [] {});
        auto* spinBox = qobject_cast<Gui::QuantitySpinBox*>(editor);
        QVERIFY(spinBox != nullptr);
        if (!spinBox) {
            return;
        }

        spinBox->setLocale(QLocale(QStringLiteral("en_US")));
        unitItem.setEditorData(spinBox, QVariant::fromValue<Base::Quantity>(Base::Quantity(10.0, "mm")));
        spinBox->show();
        spinBox->setFocus();

        auto* lineEdit = spinBox->findChild<QLineEdit*>();
        QVERIFY(lineEdit != nullptr);
        if (!lineEdit) {
            return;
        }
        lineEdit->setText(QStringLiteral("12,345.67 mm"));
        QTest::keyClick(spinBox, Qt::Key_Return);

        QCOMPARE(spinBox->rawValue(), 12345.67);
        QVERIFY(spinBox->hasValidInput());
    }

    /*
     * Regression test for quantities that are validated as expressions.
     * See https://github.com/FreeCAD/FreeCAD/issues/33388.
     *
     * PR https://github.com/FreeCAD/FreeCAD/pull/30139 introduced consolidated
     * place to verify quantities and expressions.  However, it verified
     * quantities as expressions which caused it to handle "10/2 mm" as inverse
     * length.
     */
    void test_quantityDivide()  // NOLINT
    {
        std::string docName = App::GetApplication().getUniqueDocumentName("test");
        App::Document* doc = App::GetApplication().newDocument(docName.c_str(), "testUser");
        App::DocumentObject* obj = doc->addObject("App::VarSet", "VarSet");
        const App::Property* prop = obj->addDynamicProperty("App::PropertyLength", "Length");

        const auto close = [&]() {
            App::GetApplication().closeDocument(docName.c_str());
        };

        TestPropertyUnitItem unitItem;
        QWidget parent;
        auto* editor = unitItem.createEditor(&parent, [] {});
        auto* spinBox = qobject_cast<Gui::QuantitySpinBox*>(editor);
        QVERIFY(spinBox != nullptr);
        if (!spinBox) {
            close();
            return;
        }
        spinBox->bind(*prop);

        spinBox->setLocale(QLocale(QStringLiteral("en_US")));
        unitItem.setEditorData(spinBox, QVariant::fromValue<Base::Quantity>(Base::Quantity(10.0, "mm")));
        spinBox->show();
        spinBox->setFocus();

        auto* lineEdit = spinBox->findChild<QLineEdit*>();
        QVERIFY(lineEdit != nullptr);
        if (!lineEdit) {
            close();
            return;
        }
        lineEdit->setText(QStringLiteral("10/2 mm"));
        QTest::keyClick(spinBox, Qt::Key_Return);

        QCOMPARE(spinBox->rawValue(), 5.00);
        QVERIFY(spinBox->hasValidInput());

        close();
    }

private:
    std::unique_ptr<Gui::PropertyEditor::PropertyItem> item;
};

// NOLINTEND(readability-magic-numbers)

QTEST_MAIN(testPropertyItem)

#include "PropertyItem.moc"
