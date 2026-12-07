// SPDX-License-Identifier: LGPL-2.1-or-later

#include <QApplication>
#include <QImage>
#include <QStyleFactory>
#include <QTest>

#include <Gui/QSint/actionpanel/actionlabel.h>
#include <Gui/QSint/actionpanel/actionpanelscheme.h>
#include <src/App/InitApplication.h>

class testQSintActionPanel: public QObject
{
    Q_OBJECT

private Q_SLOTS:
    void initTestCase()
    {
        tests::initApplication();
        QApplication::setStyle(QStyleFactory::create(QStringLiteral("Fusion")));
    }

    // PIT-P0279: chevrons restored after a theme change use the current palette
    void restoredChevronsFollowPalette()
    {
        auto scheme = QSint::ActionPanelScheme::defaultScheme();
        scheme->restoreActionStyle();
        QImage before = scheme->headerButtonFold.toImage();

        QPalette old = QApplication::palette();
        QPalette pal = old;
        pal.setColor(QPalette::Text, Qt::red);
        pal.setColor(QPalette::Button, Qt::blue);
        QApplication::setPalette(pal);
        scheme->clearActionStyle();
        scheme->restoreActionStyle();
        QImage after = scheme->headerButtonFold.toImage();
        QApplication::setPalette(old);

        QVERIFY(!after.isNull());
        QVERIFY(before != after);
    }

    // PIT-P0278: keyboard focus and the pressed state are visible
    void labelShowsFocusAndPressedState()
    {
        QWidget window;
        auto other = new QSint::ActionLabel(&window);
        auto label = new QSint::ActionLabel(&window);
        label->setText(QStringLiteral("Create sketch"));
        label->setGeometry(0, 30, 200, 30);
        window.resize(220, 80);
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));

        other->setFocus(Qt::OtherFocusReason);
        QApplication::processEvents();
        QImage plain = label->grab().toImage();

        QTest::keyClick(other, Qt::Key_Tab);  // keyboard focus change, as the styles expect
        QApplication::processEvents();
        QVERIFY(label->hasFocus());
        QImage focused = label->grab().toImage();
        QVERIFY(plain != focused);

        other->setFocus(Qt::OtherFocusReason);
        label->setDown(true);
        QImage pressed = label->grab().toImage();
        label->setDown(false);
        QVERIFY(plain != pressed);
    }
};

QTEST_MAIN(testQSintActionPanel)

#include "QSintActionPanel.moc"
