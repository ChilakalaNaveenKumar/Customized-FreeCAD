# SPDX-License-Identifier: LGPL-2.1-or-later

add_executable(Mesh_tests_run
        Core/Algorithm.cpp
        Core/KDTree.cpp
        Core/MeshIO.cpp
        Exporter.cpp
        Importer.cpp
        Mesh.cpp
        MeshFeature.cpp
        MeshProperties.cpp
        MeshTexture.cpp
)

target_compile_definitions(Mesh_tests_run PRIVATE DATADIR="${CMAKE_SOURCE_DIR}/data")
