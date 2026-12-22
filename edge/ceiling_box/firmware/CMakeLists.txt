cmake_minimum_required(VERSION 3.16)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
# Build only what main needs.
idf_build_set_property(MINIMAL_BUILD ON)
project(ceiling_box)
