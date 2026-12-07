// SPDX-License-Identifier: LGPL-2.1-or-later

#include <QTest>
#include <QWidget>

#include <Gui/Flag.h>

using Gui::FlagLayout;

// PIT-P0207: the flag's corner menu entries move it; the layout must support that
class testFlagLayout: public QObject
{
    Q_OBJECT

private Q_SLOTS:
    void movesAWidgetToAnotherCorner()
    {
        QWidget viewer;
        auto layout = new FlagLayout(3);
        viewer.setLayout(layout);
        auto flag = new QWidget(&viewer);
        flag->setFixedSize(50, 20);
        layout->addWidget(flag, FlagLayout::TopLeft);
        QCOMPARE(layout->position(flag), FlagLayout::TopLeft);

        layout->setPosition(flag, FlagLayout::BottomRight);
        QCOMPARE(layout->position(flag), FlagLayout::BottomRight);

        layout->setGeometry(QRect(0, 0, 400, 300));
        QVERIFY(flag->geometry().left() > 200);
        QVERIFY(flag->geometry().top() > 200);
    }

    void unknownWidgetReportsTopLeft()
    {
        FlagLayout layout(3);
        QWidget other;
        QCOMPARE(layout.position(&other), FlagLayout::TopLeft);
        layout.setPosition(&other, FlagLayout::BottomLeft);  // no effect, no crash
        QCOMPARE(layout.count(), 0);
    }
};

QTEST_MAIN(testFlagLayout)

#include "FlagLayout.moc"
