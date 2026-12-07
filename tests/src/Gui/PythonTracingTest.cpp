// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>

#include <Base/Interpreter.h>
#include <Gui/PythonTracing.h>
#include <src/App/InitApplication.h>

// PIT-P0230: console tracing must not remove a tracer installed by a debugger
TEST(PythonTracing, keepsAForeignTracer)
{
    tests::initApplication();
    Base::Interpreter().runString(
        "import sys\n"
        "def _foreign_tracer(frame, event, arg):\n"
        "    return None\n"
        "sys.settrace(_foreign_tracer)\n"
    );
    Gui::PythonTracing tracing;
    tracing.setTimeout(200);
    tracing.activate();
    tracing.deactivate();
    const std::string kept = Base::Interpreter().runStringWithKey(
        "kept = str(sys.gettrace() is _foreign_tracer)",
        "kept"
    );
    Base::Interpreter().runString("sys.settrace(None)");
    EXPECT_EQ(kept, "True");
}
