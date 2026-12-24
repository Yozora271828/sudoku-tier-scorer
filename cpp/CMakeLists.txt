cmake_minimum_required(VERSION 3.20)
if(POLICY CMP0141)
    cmake_policy(SET CMP0141 NEW)
    if(NOT DEFINED CMAKE_MSVC_DEBUG_INFORMATION_FORMAT)
        set(CMAKE_MSVC_DEBUG_INFORMATION_FORMAT "$<$<CONFIG:Debug,RelWithDebInfo>:Embedded>")
    endif()
endif()
project(sudoku_tier_scorer VERSION 0.6.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(SCORER_DEBUG_ORACLE "Force-enable unique-solution oracle checks on every step" OFF)
option(SCORER_NATIVE_ARCH "Enable host-specific SIMD/BMI instructions (-march=native or /arch:AVX2)" OFF)
option(SCORER_BUILD_TESTS "Build C++ unit and parity tests" ON)

find_package(Threads REQUIRED)

add_library(sudoku_scorer_lib STATIC
    src/core/solver.cpp
    src/storage/sdkb.cpp
    src/scorer/tier1.cpp
    src/scorer/tier2.cpp
    src/scorer/tier3.cpp
    src/scorer/tier4.cpp
    src/scorer/engine.cpp
)

target_include_directories(sudoku_scorer_lib
    PUBLIC
        ${CMAKE_CURRENT_SOURCE_DIR}/include
)
target_link_libraries(sudoku_scorer_lib PUBLIC Threads::Threads)

if(SCORER_DEBUG_ORACLE)
    target_compile_definitions(sudoku_scorer_lib PUBLIC SCORER_DEBUG_ORACLE=1)
endif()

if(MSVC)
    target_compile_options(sudoku_scorer_lib PRIVATE /W4 /permissive- /Zc:__cplusplus /utf-8)
    if(SCORER_NATIVE_ARCH)
        target_compile_options(sudoku_scorer_lib PRIVATE /arch:AVX2)
    endif()
else()
    target_compile_options(sudoku_scorer_lib PRIVATE -Wall -Wextra -Wpedantic)
    if(SCORER_NATIVE_ARCH)
        target_compile_options(sudoku_scorer_lib PRIVATE -march=native)
    endif()
endif()

add_executable(sudoku-scorer src/main.cpp)
target_link_libraries(sudoku-scorer PRIVATE sudoku_scorer_lib)

if(MSVC)
    target_compile_options(sudoku-scorer PRIVATE /W4 /permissive- /Zc:__cplusplus /utf-8)
    if(SCORER_NATIVE_ARCH)
        target_compile_options(sudoku-scorer PRIVATE /arch:AVX2)
    endif()
else()
    target_compile_options(sudoku-scorer PRIVATE -Wall -Wextra -Wpedantic)
    if(SCORER_NATIVE_ARCH)
        target_compile_options(sudoku-scorer PRIVATE -march=native)
    endif()
endif()

if(SCORER_BUILD_TESTS)
    include(CTest)
    enable_testing()

    function(scorer_add_test name src)
        add_executable(${name} ${src})
        target_link_libraries(${name} PRIVATE sudoku_scorer_lib)
        if(MSVC)
            target_compile_options(${name} PRIVATE /W4 /permissive- /Zc:__cplusplus /utf-8)
        else()
            target_compile_options(${name} PRIVATE -Wall -Wextra -Wpedantic)
        endif()
    endfunction()

    scorer_add_test(test_core_and_sdkb tests/test_core_and_sdkb.cpp)
    add_test(NAME core_and_sdkb COMMAND test_core_and_sdkb)

    scorer_add_test(test_techniques tests/test_techniques.cpp)
    add_test(NAME techniques COMMAND test_techniques)

    scorer_add_test(test_parity tests/test_parity.cpp)
    add_test(
        NAME golden_parity
        COMMAND test_parity
            "${CMAKE_CURRENT_SOURCE_DIR}/../golden/golden_2000.sdkb"
            "${CMAKE_CURRENT_SOURCE_DIR}/../golden/golden_2000_expected.csv"
            5
    )
endif()
