#!/usr/bin/env bash
# Production AppImage, following SMB USA's linuxdeploy/AppRun layout.
# Requires your verified USA ROM, cmake, ninja, gcc/g++,
# libsdl2-dev, libgl1-mesa-dev, Python 3.11+, curl, file, and patchelf.
# Usage: bash tools/build-linux.sh --rom /path/to/stock.nes --version X.Y.Z [--revision SHA] [--build DIR] [--out DIR]
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
BUILD="$REPO/build/production-linux"
OUT="$REPO/release"
VERSION=""
REVISION=""
JOBS=4
ROM=""
RELEASE=0
while [ $# -gt 0 ]; do
    case "$1" in
        --rom) ROM="$2"; shift 2;;
        --version) VERSION="$2"; shift 2;;
        --revision) REVISION="$2"; shift 2;;
        --build) BUILD="$2"; shift 2;;
        --out) OUT="$2"; shift 2;;
        --jobs) JOBS="$2"; shift 2;;
        --release) RELEASE=1; shift;;
        *) echo "Unknown argument: $1" >&2; exit 2;;
    esac
done
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo 'Pass --version X.Y.Z' >&2; exit 2; }
[[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || { echo 'Pass a positive --jobs count' >&2; exit 2; }
[ -f "$ROM" ] || { echo 'Pass --rom with your verified USA PRG0 ROM' >&2; exit 2; }
if [ -z "$REVISION" ]; then
    REVISION="$(git -C "$REPO" rev-parse HEAD)" || {
        echo 'Cannot resolve source revision; pass --revision with the exact commit SHA' >&2; exit 2;
    }
fi
[[ "$REVISION" =~ ^[0-9a-f]{40}$ ]] || { echo 'Pass --revision with the full source commit SHA' >&2; exit 2; }
APP=SuperMarioBros2Recomp
SLUG=super-mario-bros-2-recomp
# Override the bundled Windows SDL config, as in SMB USA.
SDL_CONFIG="$(pkg-config --variable=libdir sdl2)/cmake/SDL2"
source "${NESRECOMP_ROOT:-$REPO/nesrecomp}/tools/platform_common.sh"
nes_configure_build "$REPO" "$BUILD" "$APP" "$JOBS" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DSDL2_DIR="$SDL_CONFIG" -DNESRECOMP_BACKEND=cycle -DNESRECOMP_ROM="$ROM" \
    -DSMB2_COOP_NET_TEST_BOOT=OFF -DNESRECOMP_STARTUP_DIAGNOSTICS=ON \
    -DNESRECOMP_GAME_VERSION="$VERSION" -DNESRECOMP_BUILD_REVISION="$REVISION"

TOOLS="$BUILD/appimage-tools"
mkdir -p "$TOOLS" "$OUT"
# Same verified tool builds used by SMB USA. Refuse changed continuous assets.
nes_fetch_checked_tool https://github.com/linuxdeploy/linuxdeploy/releases/download/continuous/linuxdeploy-x86_64.AppImage \
    36a2d7e274d12e1050d0e9ecfe11d339ed54720b2bec464c286d53f8b07f5c62 "$TOOLS/linuxdeploy.AppImage"
nes_fetch_checked_tool https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage \
    a6d71e2b6cd66f8e8d16c37ad164658985e0cf5fcaa950c90a482890cb9d13e0 "$TOOLS/appimagetool.AppImage"
WORK="$(mktemp -d)"
trap 'rm -rf -- "$WORK"' EXIT
APPDIR="$WORK/AppDir"
mkdir "$APPDIR"
# Authored neutral icon; no owner ROM graphics are used.
python3 - "$WORK/$SLUG.png" <<'PY'
import struct, sys, zlib
def chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))
data = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 256, 256, 8, 2, 0, 0, 0))
data += chunk(b'IDAT', zlib.compress((b'\0' + bytes((40, 96, 160)) * 256) * 256)) + chunk(b'IEND', b'')
open(sys.argv[1], 'wb').write(data)
PY
cat > "$WORK/$SLUG.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Super Mario Bros. 2 USA Recomp
Exec=$APP
Icon=$SLUG
Categories=Game;
Terminal=false
EOF
"$TOOLS/linuxdeploy.AppImage" --appimage-extract-and-run --appdir "$APPDIR" \
    --executable "$BUILD/$APP" --desktop-file "$WORK/$SLUG.desktop" --icon-file "$WORK/$SLUG.png"
PACKAGE_ARGS=()
if [ "$RELEASE" = 1 ]; then PACKAGE_ARGS+=(--version "$VERSION"); fi
python3 "$REPO/tools/package_release.py" --platform linux --build "$BUILD" --stage "$APPDIR/usr/bin" "${PACKAGE_ARGS[@]}"
# AppRun keeps Mods writable beside the AppImage and never copies owner state.
rm -f "$APPDIR/AppRun"
cp "$REPO/tools/AppRun" "$APPDIR/AppRun"
chmod 0755 "$APPDIR/AppRun"
if find "$APPDIR" -type f \( -iname '*.nes' -o -iname '*.sav' -o -iname '*.srm' \
    -o -name state.toml -o -name rom.cfg -o -name debug.ini \) | grep -q .; then
    echo 'Forbidden ROM or owner state in AppDir' >&2; exit 1
fi
if [ "$RELEASE" = 1 ]; then
    IMAGE="$OUT/$APP-$VERSION-linux-x86_64.AppImage"
else
    IMAGE="$OUT/$APP-USA-NTSC-cycle-preview-linux-$VERSION-x86_64.AppImage"
fi
[ ! -e "$IMAGE" ] || { echo "Refusing to overwrite $IMAGE" >&2; exit 1; }
ARCH=x86_64 "$TOOLS/appimagetool.AppImage" --appimage-extract-and-run \
    --mksquashfs-opt=-processors --mksquashfs-opt="$JOBS" "$APPDIR" "$IMAGE"
chmod 0755 "$IMAGE"
sha256sum "$IMAGE"
