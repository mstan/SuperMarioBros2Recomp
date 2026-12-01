cmake_minimum_required(VERSION 3.20)
project(SuperMarioBros2Recomp C CXX)

set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)

set(NESRECOMP_ROOT "${CMAKE_SOURCE_DIR}/nesrecomp" CACHE PATH "NESRecomp engine checkout")

# nesrecomp/ and recomp-ui/ are git submodules (see .gitmodules); the pinned
# commit is the gitlink recorded in this repo. After cloning run setup.sh/.bat
# (git submodule update --init) to fetch them at the recorded commits.

set(NESRECOMP_ENABLE_MODS ON CACHE BOOL "Enable SMB2 package mods" FORCE)
set(NESRECOMP_BACKEND "cycle" CACHE STRING "CPU backend: cycle or legacy")
set_property(CACHE NESRECOMP_BACKEND PROPERTY STRINGS cycle legacy)
if(NESRECOMP_BACKEND STREQUAL "cycle")
    option(NESRECOMP_STARTUP_DIAGNOSTICS "Record startup logs and Windows crash dumps" ON)
    option(NESRECOMP_ENABLE_NET "Build cooperative online play" ON)
    option(NESRECOMP_NET_ICE "Build shared lobby ICE connections" ON)
    option(SMB2_COOP_NET_TEST_BOOT "Enable build-specific offline fixtures for network QA (never release)" OFF)
    mark_as_advanced(SMB2_COOP_NET_TEST_BOOT)
    set(NESRECOMP_ROM "" CACHE FILEPATH "Original SMB2 USA PRG0 ROM, not distributed")
    set(NESRECOMP_HOST_COMPILER "" CACHE FILEPATH "Optional prebuilt NESRecomp compiler")
    find_package(Python3 3.11 REQUIRED COMPONENTS Interpreter)
    execute_process(COMMAND "${Python3_EXECUTABLE}" "${NESRECOMP_ROOT}/tools/verify_usa_rom.py"
        --rom "${NESRECOMP_ROM}" --crc 57AC67AF --mapper 4 --title "Super Mario Bros. 2 USA"
        RESULT_VARIABLE _usa_rom_result)
    if(NOT _usa_rom_result EQUAL 0)
        message(FATAL_ERROR "The North American ROM profile is required for this build")
    endif()
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
        "${NESRECOMP_ROOT}/tools/verify_usa_rom.py" "${NESRECOMP_ROM}")
    include("${NESRECOMP_ROOT}/runner/cyc/project.cmake")
    nesrecomp_add_cycle_game(SuperMarioBros2Recomp
        ROM "${NESRECOMP_ROM}" GAME_CONFIG "${CMAKE_CURRENT_SOURCE_DIR}/game-cycle.toml"
        RECOMPILER "${NESRECOMP_HOST_COMPILER}" SEED_FILE "${CMAKE_CURRENT_SOURCE_DIR}/cyc_seeds.txt"
        GAME_ID "super-mario-bros-2-usa" PLAYERS 4 REGION NTSC
        WIDESCREEN WIDESCREEN_OPTIONS "${CMAKE_CURRENT_SOURCE_DIR}/mods/widescreen_options.toml"
        BOXART "${CMAKE_CURRENT_SOURCE_DIR}/boxart.tga"
        HOST_EXTRAS cycle_extras.c cycle_bridge.c game_widescreen.c mods/widescreen_plugin.c
            smb2_coop.c smb2_coop_native.c smb2_coop_play.c smb2_coop_audio.c
            "${NESRECOMP_ROOT}/runner/cyc/cyc_presentation.c")
    target_include_directories(SuperMarioBros2Recomp PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
    target_compile_definitions(SuperMarioBros2Recomp PRIVATE SMB2_CYCLE NESRECOMP_CYCLE_PRESENTATION)
    if(NESRECOMP_ENABLE_NET)
        nesrecomp_enable_recomp_net(SuperMarioBros2Recomp)
        if(SMB2_COOP_NET_TEST_BOOT)
            target_compile_definitions(SuperMarioBros2Recomp PRIVATE NESRECOMP_NET_TEST_BOOT=1)
        endif()
    endif()
    add_custom_command(TARGET SuperMarioBros2Recomp POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${CMAKE_CURRENT_SOURCE_DIR}/mods/preloaded" "$<TARGET_FILE_DIR:SuperMarioBros2Recomp>/mods")
    return()
elseif(NOT NESRECOMP_BACKEND STREQUAL "legacy")
    message(FATAL_ERROR "NESRECOMP_BACKEND must be cycle or legacy")
endif()
include(${NESRECOMP_ROOT}/runner/runner.cmake)

list(APPEND CMAKE_PREFIX_PATH "${NESRECOMP_ROOT}/runner/external/SDL2/cmake")
find_package(SDL2 REQUIRED)

set(SMB2_LEGACY_GENERATED_ROOT "${CMAKE_SOURCE_DIR}/generated" CACHE PATH "Explicit legacy generated sources")
file(GLOB SMB2_GEN CONFIGURE_DEPENDS
    "${SMB2_LEGACY_GENERATED_ROOT}/super-mario-bros-2_full*.c"
)

add_executable(SuperMarioBros2Recomp
    ${NESRECOMP_RUNNER_SOURCES}
    extras.c
    game_widescreen.c
    mods/widescreen_plugin.c
    ${SMB2_GEN}
    "${SMB2_LEGACY_GENERATED_ROOT}/super-mario-bros-2_dispatch.c"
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
# recomp-ui/ is the pinned shared launcher submodule.
set(NESRECOMP_RECOMP_UI "${CMAKE_SOURCE_DIR}/recomp-ui" CACHE PATH "recomp-ui checkout")
include("${NESRECOMP_RECOMP_UI}/recomp_ui.cmake")
recomp_target_launcher_ui(SuperMarioBros2Recomp CONSOLE nes)
add_custom_command(TARGET SuperMarioBros2Recomp POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E copy_directory
        "${CMAKE_SOURCE_DIR}/mods/preloaded"
        "$<TARGET_FILE_DIR:SuperMarioBros2Recomp>/mods")
