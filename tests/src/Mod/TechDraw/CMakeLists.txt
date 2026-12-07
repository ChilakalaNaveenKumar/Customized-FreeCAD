# SPDX-License-Identifier: LGPL-2.1-or-later

add_subdirectory(App)

target_link_libraries(TechDraw_tests_run
    GTest::gtest_main
    ${Python3_LIBRARIES}
    TechDraw
)

# TechDraw App headers include their siblings with <...>
target_include_directories(TechDraw_tests_run PRIVATE ${CMAKE_SOURCE_DIR}/src/Mod/TechDraw/App)
