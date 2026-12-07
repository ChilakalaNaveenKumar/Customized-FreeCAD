// SPDX-License-Identifier: LGPL-2.1-or-later

#pragma once

#include <QDoubleSpinBox>

namespace PartGui
{

/// A spin box without trailing zeros, so that digits can be typed after the decimal point.
class FactorSpinBox: public QDoubleSpinBox
{
public:
    using QDoubleSpinBox::QDoubleSpinBox;

    QString textFromValue(double value) const override
    {
        QString text = QDoubleSpinBox::textFromValue(value);
        const QString point = locale().decimalPoint();
        if (text.contains(point)) {
            while (text.endsWith(QLatin1Char('0'))) {
                text.chop(1);
            }
            if (text.endsWith(point)) {
                text.chop(point.size());
            }
        }
        return text;
    }
};

}  // namespace PartGui
