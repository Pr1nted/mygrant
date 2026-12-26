cmake_minimum_required(VERSION 3.20)
project(mygrant VERSION 0.2.5 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# MicroFahr compiler (optional — falls back to C++ stubs if not found)
find_program(MFC_COMPILER mfc HINTS /opt/homebrew/bin $ENV{FAHR_HOME}/bin)
if(MFC_COMPILER)
    message(STATUS "MicroFahr compiler found: ${MFC_COMPILER}")
    set(MYGRANT_USE_MFAHR ON)
else()
    message(STATUS "MicroFahr compiler not found — using C++ fallback for translation core")
    set(MYGRANT_USE_MFAHR OFF)
endif()

# mbedTLS — required for both OD WebSocket (TLS) and GD5 TLS TCP transport.
# When included as a subdirectory of OD, the parent already provides mbedtls
# targets; skip the search entirely.
if(TARGET mbedtls)
    set(MBEDTLS_LIBRARIES mbedtls mbedx509 mbedcrypto)
    set(MBEDTLS_INCLUDE_DIRS "")
    message(STATUS "mygrant: using parent project's mbedTLS targets")
else()
    find_package(PkgConfig QUIET)
    if(PkgConfig_FOUND)
        pkg_check_modules(MBEDTLS IMPORTED_TARGET mbedtls mbedx509 mbedcrypto)
    endif()

    if(NOT MBEDTLS_FOUND)
        find_package(MbedTLS QUIET)
    endif()

    if(NOT MBEDTLS_FOUND AND NOT TARGET PkgConfig::MBEDTLS)
        include(FetchContent)
        set(ENABLE_TESTING OFF CACHE BOOL "" FORCE)
        set(ENABLE_PROGRAMS OFF CACHE BOOL "" FORCE)
        FetchContent_Declare(
            mbedtls
            GIT_REPOSITORY https://github.com/Mbed-TLS/mbedtls.git
            GIT_TAG        v3.6.7
        )
        FetchContent_MakeAvailable(mbedtls)
        set(MBEDTLS_LIBRARIES mbedtls mbedx509 mbedcrypto)
        set(MBEDTLS_INCLUDE_DIRS ${mbedtls_SOURCE_DIR}/include)
        if(CMAKE_C_COMPILER_ID STREQUAL "Clang" OR CMAKE_C_COMPILER_ID STREQUAL "AppleClang")
            target_compile_options(mbedcrypto PRIVATE -Wno-unterminated-string-initialization)
            target_compile_options(mbedx509 PRIVATE -Wno-unterminated-string-initialization)
            target_compile_options(mbedtls PRIVATE -Wno-unterminated-string-initialization)
        endif()
        message(STATUS "mbedTLS fetched from source (v3.6.7)")
    else()
        if(TARGET PkgConfig::MBEDTLS)
            set(MBEDTLS_LIBRARIES PkgConfig::MBEDTLS)
            message(STATUS "mbedTLS found via pkg-config")
        else()
            message(STATUS "mbedTLS found via cmake")
        endif()
    endif()
endif()

# The bridge is a standalone CLI proxy — no raw sockets on Emscripten.
if(EMSCRIPTEN)
    message(STATUS "Mygrant bridge: skipping on Emscripten (no raw socket access)")
    return()
endif()

# Bridge library
add_library(mygrant_bridge STATIC
    src/od_codec.cpp
    src/gd5_codec.cpp
    src/fahr_ffi.cpp
    src/bridge.cpp
    src/session.cpp
    src/transport_gd5.cpp
    src/transport_ws.cpp
    third_party/od_net/WsHandshake.cpp
)
target_include_directories(mygrant_bridge PUBLIC src/ include/)
target_compile_definitions(mygrant_bridge PRIVATE MYGRANT_TOOLS_DIR="${CMAKE_CURRENT_SOURCE_DIR}/tools")
target_include_directories(mygrant_bridge PRIVATE third_party/od_net)
if(MBEDTLS_INCLUDE_DIRS)
    target_include_directories(mygrant_bridge PRIVATE ${MBEDTLS_INCLUDE_DIRS})
endif()
# Dragoman -- map format converter (enables map bundle translation). Where it
# comes from, in order:
#   1. a `dragoman` target already defined by the game that embeds Mygrant
#      (OpenDoctrines fetches it for its own translation layer);
#   2. a checkout at DRAGOMAN_DIR (default: beside this one) with a built library;
#   3. fetched from github.com/Pr1nted/dragoman at MYGRANT_DRAGOMAN_REF, unless
#      MYGRANT_FETCH_DRAGOMAN is OFF, in which case map conversion is left out.
set(DRAGOMAN_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../dragoman" CACHE PATH
    "Path to Dragoman source tree (sibling checkout)")
set(MYGRANT_DRAGOMAN_REF "v0.6.0" CACHE STRING "Dragoman tag to fetch when none is found")
option(MYGRANT_FETCH_DRAGOMAN "Fetch Dragoman when it is not already available" ON)
if(TARGET dragoman)
    message(STATUS "Dragoman: the embedding project's target")
    target_compile_definitions(mygrant_bridge PUBLIC MYGRANT_HAS_DRAGOMAN=1)
    target_link_libraries(mygrant_bridge PUBLIC dragoman)
elseif(EXISTS "${DRAGOMAN_DIR}/include/dragoman/dragoman.h")
    message(STATUS "Dragoman found at ${DRAGOMAN_DIR}")
    target_compile_definitions(mygrant_bridge PUBLIC MYGRANT_HAS_DRAGOMAN=1)
    target_include_directories(mygrant_bridge PRIVATE "${DRAGOMAN_DIR}/include")
    set(_mg_dg_inc "${DRAGOMAN_DIR}/include")
    # Prefer the build/ output; fall back to cmake-build-debug/.
    find_library(DRAGOMAN_LIB dragoman
        PATHS "${DRAGOMAN_DIR}/build" "${DRAGOMAN_DIR}/cmake-build-debug"
        NO_DEFAULT_PATH)
    if(DRAGOMAN_LIB)
        target_link_libraries(mygrant_bridge PUBLIC ${DRAGOMAN_LIB})
        message(STATUS "  linked ${DRAGOMAN_LIB}")
    else()
        message(WARNING "  dragoman header found but no library -- map conversion disabled")
        target_compile_definitions(mygrant_bridge PUBLIC MYGRANT_HAS_DRAGOMAN=0)
    endif()
elseif(MYGRANT_FETCH_DRAGOMAN)
    include(FetchContent)
    set(DRAGOMAN_BUILD_TESTS  OFF CACHE BOOL "" FORCE)
    set(DRAGOMAN_BUILD_CLI    OFF CACHE BOOL "" FORCE)
    set(DRAGOMAN_BUILD_SHARED OFF CACHE BOOL "" FORCE)
    FetchContent_Declare(dragoman
        GIT_REPOSITORY https://github.com/Pr1nted/dragoman.git
        GIT_TAG ${MYGRANT_DRAGOMAN_REF}
        GIT_SHALLOW TRUE
        EXCLUDE_FROM_ALL)
    set(_mg_skip_install "${CMAKE_SKIP_INSTALL_RULES}")
    set(CMAKE_SKIP_INSTALL_RULES ON)
    FetchContent_MakeAvailable(dragoman)
    set(CMAKE_SKIP_INSTALL_RULES "${_mg_skip_install}")
    message(STATUS "Dragoman fetched at ${MYGRANT_DRAGOMAN_REF}")
    target_compile_definitions(mygrant_bridge PUBLIC MYGRANT_HAS_DRAGOMAN=1)
    target_link_libraries(mygrant_bridge PUBLIC dragoman)
else()
    message(STATUS "Dragoman not found -- map bundle conversion disabled")
    target_compile_definitions(mygrant_bridge PUBLIC MYGRANT_HAS_DRAGOMAN=0)
endif()

target_link_libraries(mygrant_bridge PUBLIC ${MBEDTLS_LIBRARIES})
set_target_properties(mygrant_bridge PROPERTIES OUTPUT_NAME mygrant POSITION_INDEPENDENT_CODE ON)
add_library(mygrant::bridge ALIAS mygrant_bridge)

# The library a game links: libmygrant.a plus the public headers.
#   cmake --install build --prefix <dir>   ->  <dir>/lib/libmygrant.a, <dir>/include/mygrant/*.h
include(GNUInstallDirs)
install(TARGETS mygrant_bridge ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR})
install(FILES include/mygrant/mygrant.h src/bridge.h src/od_codec.h src/gd5_codec.h src/transport.h
        DESTINATION ${CMAKE_INSTALL_INCLUDEDIR}/mygrant)
install(DIRECTORY tools/ DESTINATION ${CMAKE_INSTALL_DATADIR}/mygrant/tools FILES_MATCHING PATTERN "make_*.py")
install(DIRECTORY bindings/python/ DESTINATION ${CMAKE_INSTALL_DATADIR}/mygrant/python FILES_MATCHING PATTERN "*.py")
install(FILES data/research_lines.json DESTINATION ${CMAKE_INSTALL_DATADIR}/mygrant)
# Winsock on Windows.
if(WIN32)
    target_link_libraries(mygrant_bridge PUBLIC ws2_32)
endif()

# The same library as a shared object, for hosts that load it at run time
# (Greater Diplomacy 5 is Python: bindings/python/mygrant.py uses ctypes).
# Off when a game embeds Mygrant (it links the static library); on standalone.
if(CMAKE_VERSION VERSION_GREATER_EQUAL 3.21 AND PROJECT_IS_TOP_LEVEL)
    set(_mg_shared_default ON)
elseif(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    set(_mg_shared_default ON)
else()
    set(_mg_shared_default OFF)
endif()
option(MYGRANT_BUILD_SHARED "Build libmygrant as a shared library (for ctypes and other FFI)" ${_mg_shared_default})
if(MYGRANT_BUILD_SHARED)
    add_library(mygrant_shared SHARED
        src/od_codec.cpp src/gd5_codec.cpp src/fahr_ffi.cpp src/bridge.cpp src/session.cpp
        src/transport_gd5.cpp src/transport_ws.cpp third_party/od_net/WsHandshake.cpp)
    target_include_directories(mygrant_shared PUBLIC src/ include/)
    target_include_directories(mygrant_shared PRIVATE third_party/od_net)
    if(MBEDTLS_INCLUDE_DIRS)
        target_include_directories(mygrant_shared PRIVATE ${MBEDTLS_INCLUDE_DIRS})
    endif()
    if(_mg_dg_inc)
        target_include_directories(mygrant_shared PRIVATE "${_mg_dg_inc}")
    endif()
    target_compile_definitions(mygrant_shared PRIVATE MYGRANT_BUILDING_SHARED=1
        MYGRANT_TOOLS_DIR="${CMAKE_CURRENT_SOURCE_DIR}/tools")
    get_target_property(_mg_defs mygrant_bridge COMPILE_DEFINITIONS)
    get_target_property(_mg_pubdefs mygrant_bridge INTERFACE_COMPILE_DEFINITIONS)
    if(_mg_pubdefs)
        target_compile_definitions(mygrant_shared PUBLIC ${_mg_pubdefs})
    endif()
    get_target_property(_mg_libs mygrant_bridge INTERFACE_LINK_LIBRARIES)
    if(_mg_libs)
        target_link_libraries(mygrant_shared PUBLIC ${_mg_libs})
    endif()
    if(WIN32)
        target_link_libraries(mygrant_shared PUBLIC ws2_32)
    endif()
    # ARCHIVE_OUTPUT_NAME: on Windows the DLL's import library would otherwise be
    # mygrant.lib, the static library's name.
    set_target_properties(mygrant_shared PROPERTIES OUTPUT_NAME mygrant ARCHIVE_OUTPUT_NAME mygrant_import
                          CXX_VISIBILITY_PRESET hidden)
    add_library(mygrant::shared ALIAS mygrant_shared)
    install(TARGETS mygrant_shared LIBRARY DESTINATION ${CMAKE_INSTALL_LIBDIR}
            RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
endif()

option(MYGRANT_BUILD_CLI "Build the mygrant bridge CLI executable" ON)
option(MYGRANT_BUILD_TESTS "Build mygrant tests" ON)

if(MYGRANT_BUILD_CLI)
    add_executable(odmcl src/main.cpp)
    target_link_libraries(odmcl PRIVATE mygrant_bridge)
endif()

if(NOT MYGRANT_BUILD_TESTS)
    return()
endif()

# Tests
enable_testing()
add_executable(mygrant_test
    tests/translate_test.cpp
)
target_link_libraries(mygrant_test PRIVATE mygrant_bridge)
add_test(NAME mygrant_translate COMMAND mygrant_test)

add_executable(mygrant_ffi_test
    tests/fahr_ffi_test.cpp
)
target_link_libraries(mygrant_ffi_test PRIVATE mygrant_bridge)
add_test(NAME mygrant_ffi COMMAND mygrant_ffi_test)

add_executable(mygrant_gd5_test
    tests/gd5_codec_test.cpp
)
target_link_libraries(mygrant_gd5_test PRIVATE mygrant_bridge)
add_test(NAME mygrant_gd5 COMMAND mygrant_gd5_test)

add_executable(mygrant_od_test
    tests/od_codec_test.cpp
)
target_link_libraries(mygrant_od_test PRIVATE mygrant_bridge)
add_test(NAME mygrant_od COMMAND mygrant_od_test)

find_package(Python3 QUIET COMPONENTS Interpreter)
if(Python3_FOUND)
    add_test(NAME mygrant_research_map
             COMMAND ${Python3_EXECUTABLE} -I ${CMAKE_CURRENT_SOURCE_DIR}/tests/research_map_test.py)
endif()
