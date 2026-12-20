# ESP-IDF project file (PlatformIO drives it).
cmake_minimum_required(VERSION 3.16)
# The app version nodes report in heartbeats and compare in OTA checks.
if(DEFINED ENV{NTW_FW_VERSION} AND NOT "$ENV{NTW_FW_VERSION}" STREQUAL "")
    set(PROJECT_VER "$ENV{NTW_FW_VERSION}")
else()
    set(PROJECT_VER "0.0.0-dev")
endif()
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(ntw-node)
