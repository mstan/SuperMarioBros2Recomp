cmake_minimum_required(VERSION 3.20)
project(SuperMarioBros2Recomp C CXX)

set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)

set(NESRECOMP_ROOT "${CMAKE_SOURCE_DIR}/nesrecomp" CACHE PATH "NESRecomp engine checkout")

# nesrecomp/ and recomp-ui/ are git submodules (see .gitmodules); the pinned
# commit is the gitlink recorded in this repo. After cloning run setup.sh/.bat
# (git submodule update --init) to fetch them at the recorded commits.

set(NESRECOMP_ENABLE_MODS ON CACHE BOOL "Enable SMB2 package mods" FORCE)
include(${NESRECOMP_ROOT}/runner/runner.cmake)

list(APPEND CMAKE_PREFIX_PATH "${NESRECOMP_ROOT}/runner/external/SDL2/cmake")
find_package(SDL2 REQUIRED)

file(GLOB SMB2_GEN CONFIGURE_DEPENDS
    "${CMAKE_SOURCE_DIR}/generated/super-mario-bros-2_full*.c"
)

add_executable(SuperMarioBros2Recomp
    ${NESRECOMP_RUNNER_SOURCES}
    extras.c
    game_widescreen.c
    mods/widescreen_plugin.c
    ${SMB2_GEN}
    generated/super-mario-bros-2_dispatch.c
)

target_compile_definitions(SuperMarioBros2Recomp PRIVATE
    NESRECOMP_SPLIT_PARTS_EXTERNAL
    NESRECOMP_GAME_ID="super-mario-bros-2-usa"
    NESRECOMP_GAME_ROM_CRC32="57ac67af"
    NESRECOMP_GAME_PLAYERS=1)

target_include_directories(SuperMarioBros2Recomp PRIVATE
    ${NESRECOMP_RUNNER_INCLUDE_DIRS}
    ${CMAKE_SOURCE_DIR}
    ${SDL2_INCLUDE_DIRS}
)

target_link_libraries(SuperMarioBros2Recomp PRIVATE ${SDL2_LIBRARIES})

if(WIN32)
    target_link_libraries(SuperMarioBros2Recomp PRIVATE ws2_32 dbghelp)
    add_custom_command(TARGET SuperMarioBros2Recomp POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_if_different
            "${NESRECOMP_ROOT}/runner/external/SDL2/lib/x64/SDL2.dll"
            "$<TARGET_FILE_DIR:SuperMarioBros2Recomp>"
    )
endif()

if(MSVC)
    target_compile_options(SuperMarioBros2Recomp PRIVATE /W3 /WX-)
    target_compile_options(SuperMarioBros2Recomp PRIVATE /wd4102)
endif()

# ---- Pre-boot GUI launcher (recomp-ui / Dear ImGui) ----
# recomp-ui/ is a directory junction -> the shared recomp-ui checkout.
include(${CMAKE_SOURCE_DIR}/recomp-ui/recomp_ui.cmake)
recomp_target_launcher_ui(SuperMarioBros2Recomp CONSOLE nes)
add_custom_command(TARGET SuperMarioBros2Recomp POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E copy_directory
        "${CMAKE_SOURCE_DIR}/mods/preloaded"
        "$<TARGET_FILE_DIR:SuperMarioBros2Recomp>/mods")
