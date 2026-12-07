# SPDX-License-Identifier: LGPL-2.1-or-later

add_subdirectory(Dialogs)
add_subdirectory(propertyeditor)

# Standard C++ GTest tests
add_executable(Gui_tests_run
        ArcEngineTest.cpp
        Assistant.cpp
        Camera.cpp
        ColorScaleOverlayTest.cpp
        FileDialog.cpp
        SaveConflictTest.cpp
        StyleParameters/DiagnosticsCapture.h
        StyleParameters/ValueMatchers.h
        StyleParameters/ValueMatchers.cpp
        StyleParameters/StyleParametersApplicationTest.cpp
        StyleParameters/ParserTest.cpp
        StyleParameters/ParserRobustnessTest.cpp
        StyleParameters/ParameterManagerTest.cpp
        StyleParameters/YamlParameterSourceTest.cpp
        StyleParameters/DiagnosticsTest.cpp
        StyleParameters/ValueAccessTest.cpp
        StyleParameters/EdgesTest.cpp
        StyleParameters/CornersTest.cpp
        StyleParameters/GradientTest.cpp
        StyleParameters/ColorShadingTest.cpp
        InputHintTest.cpp
        ViewProviderDoubleClick.cpp
        NativeGesturePinchTest.cpp
        NavigationStylePinchTest.cpp
        NavigationStyleZoomTest.cpp
        NavigationStyleWheelTest.cpp
        PlacementCenterTest.cpp
        ProjectUtilityTest.cpp
        ThemeEditorModelTest.cpp
        PreferencePackTest.cpp
        PythonTracingTest.cpp
        QtCoinCompatibilityTest.cpp
        QuarterInputDeviceTest.cpp
        QuarterKeyboardTest.cpp
        SelectionTest.cpp
        SoDatumLabelTest.cpp
        SvgVectorizeTest.cpp
        SoFCOffscreenRendererTest.cpp
        SoFCSelectionContextTest.cpp
        SoMouseWheelEventTest.cpp
        TryAndReportTest.cpp
        SoFCColorBarTest.cpp
)

# Qt tests
setup_qt_test(ObjectSelection)
setup_qt_test(TranslatorLocale)
setup_qt_test(InputField)
setup_qt_test(QuantitySpinBox)
setup_qt_test(NumericLocaleConsumers)
setup_qt_test(FlagLayout)
setup_qt_test(ComboBoxShortcut)
setup_qt_test(ExpLineEdit)
setup_qt_test(QSintActionPanel)
setup_qt_test(QuarterRenderManager)

target_link_libraries(Gui_tests_run PRIVATE
    GTest::gmock_main
    ${Python3_LIBRARIES}
    FreeCADApp
    FreeCADGui
)

if(WIN32)
    target_compile_definitions(Gui_tests_run PRIVATE QUARTER_DLL)
endif()
