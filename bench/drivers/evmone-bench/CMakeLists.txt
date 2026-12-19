# evmone-bench: the timing driver for evmone (see main.cpp).
#
# It is built AGAINST an existing evmone checkout and its CMake build tree: it links
# the libraries that tree already holds (the interpreter libevmone.so, the
# state-transition library libevmone-state.a, the precompiles) and compiles nothing
# of evmone again, so the engine that is timed is exactly the baseline build.
#
#   cmake -S bench/drivers/evmone-bench -B bench/drivers/evmone-bench/build -G Ninja \
#         [-DEVMONE_SOURCE_DIR=~/work/baselines/evmone] [-DEVMONE_BUILD_DIR=<source>/build]
#   cmake --build bench/drivers/evmone-bench/build
#
# The compiler, CMAKE_CXX_FLAGS, build type and the x86-64 micro-architecture level
# are read from the evmone build tree's CMakeCache.txt, so the driver's one source
# file is compiled the way evmone's own test tools were.

cmake_minimum_required(VERSION 3.22)

set(EVMONE_SOURCE_DIR "$ENV{HOME}/work/baselines/evmone" CACHE PATH "The evmone checkout")
set(EVMONE_BUILD_DIR "${EVMONE_SOURCE_DIR}/build" CACHE PATH "The evmone CMake build tree")

if(NOT EXISTS "${EVMONE_BUILD_DIR}/CMakeCache.txt")
    message(FATAL_ERROR "No CMakeCache.txt in EVMONE_BUILD_DIR=${EVMONE_BUILD_DIR}")
endif()

# Read the settings of the evmone build (before project(), so that the compiler applies).
load_cache("${EVMONE_BUILD_DIR}" READ_WITH_PREFIX EVMONE_CACHE_
    CMAKE_CXX_COMPILER CMAKE_CXX_FLAGS CMAKE_BUILD_TYPE EVMONE_X86_64_ARCH_LEVEL intx_DIR)

set(CMAKE_CXX_COMPILER "${EVMONE_CACHE_CMAKE_CXX_COMPILER}")
set(CMAKE_BUILD_TYPE "${EVMONE_CACHE_CMAKE_BUILD_TYPE}")
set(CMAKE_CXX_FLAGS "${EVMONE_CACHE_CMAKE_CXX_FLAGS}")

project(evmone-bench-driver LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# intx comes from the Hunter install prefix the evmone build used:
# intx_DIR = <prefix>/lib/cmake/intx.
get_filename_component(EVMONE_DEPS_PREFIX "${EVMONE_CACHE_intx_DIR}/../../.." ABSOLUTE)
if(NOT EXISTS "${EVMONE_DEPS_PREFIX}/include/intx/intx.hpp")
    message(FATAL_ERROR "intx not found under ${EVMONE_DEPS_PREFIX} (intx_DIR=${EVMONE_CACHE_intx_DIR})")
endif()

set(EVMONE_LIBS
    "${EVMONE_BUILD_DIR}/lib/libevmone-state.a"
    "${EVMONE_BUILD_DIR}/lib/libevmone.so"
    "${EVMONE_BUILD_DIR}/lib/evmone_precompiles/libevmone_precompiles.a"
    "${EVMONE_BUILD_DIR}/deps/src/blst/libblst.a"
)
foreach(lib IN LISTS EVMONE_LIBS)
    if(NOT EXISTS "${lib}")
        message(FATAL_ERROR "Missing ${lib}: build evmone first (with -DEVMONE_TESTING=ON)")
    endif()
endforeach()

add_executable(evmone-bench main.cpp)
target_include_directories(evmone-bench PRIVATE
    "${EVMONE_SOURCE_DIR}"                 # <test/state/...>
    "${EVMONE_SOURCE_DIR}/include"         # <evmone/evmone.h>
    "${EVMONE_SOURCE_DIR}/evmc/include"    # <evmc/...>
    "${EVMONE_SOURCE_DIR}/lib"             # <evmone_precompiles/...>
)
target_include_directories(evmone-bench SYSTEM PRIVATE "${EVMONE_DEPS_PREFIX}/include")
target_compile_options(evmone-bench PRIVATE -Wall -Wextra)
# evmone adds -march=x86-64-v<level> to every target when the level is 2 or more
# (CMakeLists.txt of evmone); do the same so the driver matches the libraries.
if(EVMONE_CACHE_EVMONE_X86_64_ARCH_LEVEL GREATER_EQUAL 2)
    target_compile_options(evmone-bench PRIVATE "-march=x86-64-v${EVMONE_CACHE_EVMONE_X86_64_ARCH_LEVEL}")
endif()
target_link_libraries(evmone-bench PRIVATE ${EVMONE_LIBS})
set_target_properties(evmone-bench PROPERTIES
    BUILD_RPATH "${EVMONE_BUILD_DIR}/lib"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}"
)

message(STATUS "evmone source:  ${EVMONE_SOURCE_DIR}")
message(STATUS "evmone build:   ${EVMONE_BUILD_DIR}")
message(STATUS "compiler:       ${CMAKE_CXX_COMPILER}")
message(STATUS "flags:          ${CMAKE_CXX_FLAGS} (build type ${CMAKE_BUILD_TYPE}, arch level ${EVMONE_CACHE_EVMONE_X86_64_ARCH_LEVEL})")
