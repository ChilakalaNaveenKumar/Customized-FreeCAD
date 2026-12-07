// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>
#include <gmock/gmock.h>

#include <Python.h>

#include <exception>
#include <istream>
#include <iterator>
#include <string>
#include <numbers>
#include <stdexcept>

#include <CXX/Exception.hxx>

#include "Base/Exception.h"
#include "Base/Interpreter.h"
#include "Base/PyException.h"
#include "Base/SmartPtrPy.h"
#include "Base/Stream.h"

#include "CXX/Objects.hxx"

/**
 * @brief Test fixture for Base::pyWrapCppExceptions and the pyThrowWrapped* helpers.
 *
 * NOTE: Constructing a Py::Exception sets the active Python error indicator, so the interpreter
 * must be initialized and the error state cleared between tests.
 */
class PyExceptionTest: public ::testing::Test
{
protected:
    void SetUp() override
    {
        Py_Initialize();
        gilState = PyGILState_Ensure();
    }

    void TearDown() override
    {
        if (PyErr_Occurred() != nullptr) {
            PyErr_Clear();
        }
        PyGILState_Release(gilState);
    }

private:
    PyGILState_STATE gilState {};
};

TEST_F(PyExceptionTest, goodCallDoesNotThrow)  // NOLINT
{
    bool goodCall {false};
    goodCall = Base::pyWrapCppExceptions([&]() { return true; }, true);
    ASSERT_TRUE(goodCall);
}

TEST_F(PyExceptionTest, pythonExceptionsPropagate)  // NOLINT
{
    EXPECT_THROW( //NOLINT
        Base::pyWrapCppExceptions([&]() {
                throw Py::IndexError();
            }, true),
            Py::IndexError
    );
}

TEST_F(PyExceptionTest, outOfRangeMapsToIndexError)  // NOLINT
{
    EXPECT_THROW( //NOLINT
        Base::pyWrapCppExceptions([&]() {
                throw std::out_of_range("Test out-of-range exception");
            }, true),
            Py::IndexError
    );
}

TEST_F(PyExceptionTest, lengthErrorMapsToIndexError)  // NOLINT
{
    EXPECT_THROW( //NOLINT
        Base::pyWrapCppExceptions([&]() {
                throw std::length_error("Test length-error exception");
            }, true),
            Py::IndexError
    );
}

TEST_F(PyExceptionTest, otherLogicErrorsMapToValueError)  // NOLINT
{
    EXPECT_THROW( //NOLINT
        Base::pyWrapCppExceptions([&]() {
                throw std::logic_error("true = false");
            }, true),
            Py::ValueError
    );
}

TEST_F(PyExceptionTest, badAllocMapsToMemoryError)  // NOLINT
{
    EXPECT_THROW( //NOLINT
        Base::pyWrapCppExceptions([&]() {
                throw std::bad_alloc();
            }, true),
            Py::MemoryError
    );
}

TEST_F(PyExceptionTest, nonExceptionTypeMapsToRuntimError)  // NOLINT
{
    using ::testing::HasSubstr;
    try {
        Base::pyWrapCppExceptions([&]() { throw std::numbers::pi_v<float>; });
        FAIL() << "expected a Py::RuntimeError";
    }
    catch (Py::RuntimeError& e) {
        const Py::Object value = e.errorValue();
        e.clear();
        EXPECT_THAT(value.as_string(), HasSubstr("float"));
    }

    catch (...) {
        FAIL() << "expected Py::RuntimeError, got something else";
    }
}

// PIT-P0130: assigning a SmartPtr to itself must not free the only reference
TEST_F(PyExceptionTest, smartPtrSelfAssignmentKeepsObject)  // NOLINT
{
    PyObject* set = PySet_New(nullptr);
    PyObject* ref = PyWeakref_NewRef(set, nullptr);
    {
        Py::SmartPtr ptr(set, true);
        Py::SmartPtr& alias = ptr;
        ptr = alias;
        PyObject* target = PyObject_CallNoArgs(ref);
        EXPECT_EQ(target, set);
        Py_XDECREF(target);
    }
    Py_DECREF(ref);
}

// PIT-P0128: a text stream returns more UTF-8 bytes than characters requested
TEST_F(PyExceptionTest, pyStreambufReadsMultibyteText)  // NOLINT
{
    std::string text;
    for (int i = 0; i < 200; ++i) {
        text += "\xE2\x82\xAC\xF0\x9F\x98\x80";  // three and four byte characters
    }
    PyObject* io = PyImport_ImportModule("io");
    ASSERT_NE(io, nullptr);
    PyObject* stringIO = PyObject_CallMethod(io, "StringIO", "s", text.c_str());
    ASSERT_NE(stringIO, nullptr);
    {
        Base::PyStreambuf buf(stringIO);
        std::istream in(&buf);
        std::string result {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
        EXPECT_EQ(result, text);
    }
    Py_DECREF(stringIO);
    Py_DECREF(io);
}

TEST_F(PyExceptionTest, pyStreambufTextRequestFitsBuffer)  // NOLINT
{
    PyObject* globals = PyDict_New();
    PyDict_SetItemString(globals, "__builtins__", PyEval_GetBuiltins());
    PyObject* res = PyRun_String(
        "class Reader:\n"
        "    encoding = 'utf-8'\n"
        "    def __init__(self):\n"
        "        self.left, self.most = 1000, 0\n"
        "    def read(self, n):\n"
        "        self.most = max(self.most, n)\n"
        "        k = min(n, self.left)\n"
        "        self.left -= k\n"
        "        return '\\u00e9' * k\n"
        "reader = Reader()\n",
        Py_file_input,
        globals,
        globals
    );
    ASSERT_NE(res, nullptr);
    Py_DECREF(res);
    PyObject* reader = PyDict_GetItemString(globals, "reader");
    std::string result;
    {
        Base::PyStreambuf buf(reader, 256, 8);
        std::istream in(&buf);
        result.assign(std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>());
    }
    EXPECT_EQ(result.size(), 2000U);
    PyObject* most = PyObject_GetAttrString(reader, "most");
    EXPECT_LE(PyLong_AsLong(most) * 4, 256 + 8);  // worst-case UTF-8 size fits the buffer
    Py_DECREF(most);
    Py_DECREF(globals);
}

// PIT-P0188: an error without traceback or Python frame replaces the previous error's data
TEST_F(PyExceptionTest, errorWithoutFrameIsNotStale)  // NOLINT
{
    PyErr_SetString(PyExc_KeyError, "fresh");
    Base::PyException error;
    EXPECT_EQ(error.getPyExceptionType(), PyExc_KeyError);
    EXPECT_NE(error.getErrorType().find("KeyError"), std::string::npos);
}

// PIT-P0183: runStringArg runs the whole command even when it is longer than 1024 characters
TEST_F(PyExceptionTest, runStringArgLongCommand)  // NOLINT
{
    const std::string value(3000, 'x');
    Base::Interpreter().runStringArg("long_value_length = len('%s')", value.c_str());
    PyObject* main = PyImport_AddModule("__main__");
    PyObject* length = PyObject_GetAttrString(main, "long_value_length");
    ASSERT_NE(length, nullptr);
    EXPECT_EQ(PyLong_AsLong(length), 3000);
    Py_DECREF(length);
}
