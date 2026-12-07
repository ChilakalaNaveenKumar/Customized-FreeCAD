// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <QKeyEvent>
#include <Inventor/SoDB.h>
#include <Inventor/events/SoKeyboardEvent.h>

#include <Gui/Quarter/devices/Keyboard.h>

using SIM::Coin3D::Quarter::Keyboard;

namespace
{
SoKeyboardEvent::Key translate(int qtKey, Qt::KeyboardModifiers modifiers, const QString& text)
{
    SoDB::init();
    Keyboard keyboard(nullptr);
    QKeyEvent event(QEvent::KeyPress, qtKey, modifiers, text);
    auto soEvent = static_cast<const SoKeyboardEvent*>(keyboard.translateEvent(&event));
    return soEvent ? soEvent->getKey() : SoKeyboardEvent::ANY;
}
}  // namespace

// PIT-P0282: Qt reports keypad * and / as Key_Asterisk and Key_Slash with KeypadModifier
TEST(QuarterKeyboard, keypadMultiplyAndDivideAreMapped)
{
    EXPECT_EQ(translate(Qt::Key_Asterisk, Qt::KeypadModifier, "*"), SoKeyboardEvent::PAD_MULTIPLY);
    EXPECT_EQ(translate(Qt::Key_Slash, Qt::KeypadModifier, "/"), SoKeyboardEvent::PAD_DIVIDE);
}

TEST(QuarterKeyboard, backtickIsGrave)
{
    EXPECT_EQ(translate(Qt::Key_QuoteLeft, Qt::NoModifier, "`"), SoKeyboardEvent::GRAVE);
}
