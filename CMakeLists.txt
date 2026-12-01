cmake_minimum_required(VERSION 3.20)
project(SuperMarioBros2Recomp C CXX)

set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)

set(NESRECOMP_ROOT "${CMAKE_SOURCE_DIR}/nesrecomp" CACHE PATH "NESRecomp engine checkout")

# nesrecomp/ and recomp-ui/ are git submodules (see .gitmodules); the pinned
# commit is the gitlink recorded in this repo. After cloning run setup.sh/.bat
# (git submodule update --init) to fetch them at the recorded commits.
# Code generation runs at configure time, into the build directory.

option(NESRECOMP_STARTUP_DIAGNOSTICS "Record startup logs and Windows crash dumps" ON)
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
        smb2_coop.c smb2_coop_native.c smb2_coop_play.c smb2_coop_audio.c)
nesrecomp_add_cycle_components(SuperMarioBros2Recomp presentation)
target_include_directories(SuperMarioBros2Recomp PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")

# Online co-op: this title opts in to the engine's netplay.
nesrecomp_enable_recomp_net(SuperMarioBros2Recomp)
if(SMB2_COOP_NET_TEST_BOOT)
    target_compile_definitions(SuperMarioBros2Recomp PRIVATE NESRECOMP_NET_TEST_BOOT=1)
endif()
add_custom_command(TARGET SuperMarioBros2Recomp POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E copy_directory
        "${CMAKE_CURRENT_SOURCE_DIR}/mods/preloaded" "$<TARGET_FILE_DIR:SuperMarioBros2Recomp>/mods")
