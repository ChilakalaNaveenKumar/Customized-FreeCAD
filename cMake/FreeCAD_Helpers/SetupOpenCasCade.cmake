macro(SetupOpenCasCade)
    find_package(OCC)
    if(NOT OCC_FOUND)
        message(FATAL_ERROR "================================================================\n"
                            "OpenCASCADE not found!\n"
                            "================================================================\n")
    endif()
    # ShapeFix_Solid as used by Part needs OCCT 7.6.3 (GH-26875)
    if(OCC_VERSION_STRING VERSION_LESS 7.6.3)
        message(FATAL_ERROR "================================================================\n"
                            "OpenCASCADE ${OCC_VERSION_STRING} found, but version 7.6.3 or newer is required!\n"
                            "================================================================\n")
    endif()
endmacro()
