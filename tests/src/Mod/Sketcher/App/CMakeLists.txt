# SPDX-License-Identifier: LGPL-2.1-or-later

add_executable(Sketcher_tests_run
        Constraint.cpp
        PythonConverter.cpp
        SketcherTestHelpers.cpp
        SketchObject.cpp
        SketchObjectRegressions.cpp
        SketchObjectChanges.cpp
        SketchObjectSymmetric.cpp
)

add_subdirectory(planegcs)
