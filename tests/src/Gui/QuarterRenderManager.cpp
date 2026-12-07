// SPDX-License-Identifier: LGPL-2.1-or-later

#include <QTest>

#include <Inventor/SoRenderManager.h>

#include <Gui/Quarter/Quarter.h>
#include <Gui/Quarter/QuarterWidget.h>
#include <src/App/InitApplication.h>

using SIM::Coin3D::Quarter::QuarterWidget;

// PIT-P0284: a swapped-in render manager redraws the widget; a swapped-out one no longer calls it
class testQuarterRenderManager: public QObject
{
    Q_OBJECT

private Q_SLOTS:
    void initTestCase()
    {
        tests::initApplication();
        SIM::Coin3D::Quarter::Quarter::init();
    }

    void swappedManagersGetAndLoseTheRenderCallback()
    {
        auto first = new SoRenderManager;
        auto second = new SoRenderManager;
        {
            QuarterWidget widget;
            widget.setSoRenderManager(first);
            QVERIFY(first->isAutoRedraw());
            widget.setSoRenderManager(second);
            QVERIFY(second->isAutoRedraw());
            QVERIFY(!first->isAutoRedraw());
        }
        QVERIFY(!second->isAutoRedraw());
        delete first;
        delete second;
    }
};

QTEST_MAIN(testQuarterRenderManager)

#include "QuarterRenderManager.moc"
