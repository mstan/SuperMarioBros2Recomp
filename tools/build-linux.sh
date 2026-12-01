#!/usr/bin/env bash
# Title policy only; platform orchestration belongs to the pinned engine.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
NES_ENGINE="${NESRECOMP_ROOT:-$REPO/nesrecomp}"
APP_NAME="SuperMarioBros2"
RELEASE_SLUG="SuperMarioBros2Recomp"
CMAKE_TARGET="SuperMarioBros2Recomp"
ROM_EXTS="nes"                             # AppRun auto-finds *.nes next to the AppImage
EXTRA_ARGS=""
REGEN_CMD=""                               # code generation runs at CMake configure, into the build tree
PREBUILD_CMD=""
POSTBUILD_CMD=""
PROD_CMAKE_FLAGS=( )
DEBUG_CMAKE_FLAGS=( -DNESRECOMP_DEV_UI=ON )
source "$NES_ENGINE/tools/build_cycle_linux.sh" "$@"
