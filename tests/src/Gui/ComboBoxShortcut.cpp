// SPDX-License-Identifier: LGPL-2.1-or-later

#include <QComboBox>
#include <QKeyEvent>
#include <QTest>
#include <QToolBar>

#include <Gui/ShortcutManager.h>
#include <src/App/InitApplication.h>

// GH-27018: typed letters in a focused combo box must not be taken by application shortcuts
class testComboBoxShortcut: public QObject
{
    Q_OBJECT

    static bool overrideAccepted(QWidget* focus, int key, const QString& text)
    {
        focus->activateWindow();
        focus->setFocus();
        QApplication::processEvents();
        QKeyEvent event(QEvent::ShortcutOverride, key, Qt::NoModifier, text);
        event.ignore();
        Gui::ShortcutManager::instance();  // installs itself as the application event filter
        QCoreApplication::sendEvent(focus, &event);
        return event.isAccepted() && QApplication::focusWidget() == focus;
    }

private Q_SLOTS:
    void initTestCase()
    {
        tests::initApplication();
    }

    void letterGoesToAFocusedComboBox()
    {
        QWidget window;
        auto combo = new QComboBox(&window);
        combo->addItems({QStringLiteral("Dimension"), QStringLiteral("Through all")});
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));
        QVERIFY(overrideAccepted(combo, Qt::Key_T, QStringLiteral("t")));
    }

    void toolBarComboBoxKeepsShortcuts()
    {
        QWidget window;
        auto bar = new QToolBar(&window);
        auto combo = new QComboBox;
        combo->addItem(QStringLiteral("Part Design"));
        bar->addWidget(combo);
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));
        QVERIFY(!overrideAccepted(combo, Qt::Key_T, QStringLiteral("t")));
    }
};

QTEST_MAIN(testComboBoxShortcut)

#include "ComboBoxShortcut.moc"
