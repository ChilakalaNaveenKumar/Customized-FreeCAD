macro(SetupMatplotlib)
# ------------------------------ Matplotlib ------------------------------

    find_package(Matplotlib)
    if (NOT MATPLOTLIB_FOUND)
        message("=====================================================\n"
                "Matplotlib not found, Plot module won't be available.\n"
                "=====================================================\n")
    endif()

endmacro(SetupMatplotlib)
