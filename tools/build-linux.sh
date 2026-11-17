#!/usr/bin/env bash
# Production AppImage, following SMB USA's linuxdeploy/AppRun layout.
# Requires your verified USA ROM, cmake, ninja, gcc/g++,
# libsdl2-dev, libgl1-mesa-dev, Python 3.11+, curl, file, and patchelf.
# Usage: bash tools/build-linux.sh --rom /path/to/stock.nes --version 1.0.0 [--build DIR] [--out DIR]
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
BUILD="$REPO/build/production-linux"
OUT="$REPO/release"
VERSION=""
JOBS=8
ROM=""
while [ $# -gt 0 ]; do
    case "$1" in
        --rom) ROM="$2"; shift 2;;
        --version) VERSION="$2"; shift 2;;
        --build) BUILD="$2"; shift 2;;
        --out) OUT="$2"; shift 2;;
        --jobs) JOBS="$2"; shift 2;;
        *) echo "Unknown argument: $1" >&2; exit 2;;
    esac
done
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo 'Pass --version X.Y.Z' >&2; exit 2; }
[ -f "$ROM" ] || { echo 'Pass --rom with your verified USA PRG0 ROM' >&2; exit 2; }
APP=SuperMarioBros2Recomp
SLUG=super-mario-bros-2-recomp
# Override the bundled Windows SDL config, as in SMB USA.
SDL_CONFIG="$(pkg-config --variable=libdir sdl2)/cmake/SDL2"
cmake -S "$REPO" -B "$BUILD" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DSDL2_DIR="$SDL_CONFIG" -DNESRECOMP_BACKEND=cycle -DNESRECOMP_ROM="$ROM" \
    -DSMB2_COOP_NET_TEST_BOOT=OFF
cmake --build "$BUILD" --target "$APP" -j"$JOBS"

TOOLS="$BUILD/appimage-tools"
mkdir -p "$TOOLS" "$OUT"
# Same verified tool builds used by SMB USA. Refuse changed continuous assets.
fetch_tool() {
    local url="$1" sha="$2" dest="$3"
    if [ ! -f "$dest" ] || [ "$(sha256sum "$dest" | cut -d' ' -f1)" != "$sha" ]; then
        curl -fL --retry 3 "$url" -o "$dest.tmp"
        printf '%s  %s\n' "$sha" "$dest.tmp" | sha256sum -c -
        mv "$dest.tmp" "$dest"
    fi
    chmod 0755 "$dest"
}
fetch_tool https://github.com/linuxdeploy/linuxdeploy/releases/download/continuous/linuxdeploy-x86_64.AppImage \
    36a2d7e274d12e1050d0e9ecfe11d339ed54720b2bec464c286d53f8b07f5c62 "$TOOLS/linuxdeploy.AppImage"
fetch_tool https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage \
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
python3 "$REPO/tools/package_release.py" --platform linux --build "$BUILD" --stage "$APPDIR/usr/bin"
# AppRun keeps Mods writable beside the AppImage and never copies owner state.
rm -f "$APPDIR/AppRun"
cat > "$APPDIR/AppRun" <<'SH'
#!/bin/sh
set -eu
HERE="$(dirname "$(readlink -f "$0")")"
export LD_LIBRARY_PATH="$HERE/usr/lib:${LD_LIBRARY_PATH:-}"
export SDL_JOYSTICK_HIDAPI_STEAM=1
export SDL_GAMECONTROLLER_ALLOW_STEAM_VIRTUAL_GAMEPAD=1
SELF="${APPIMAGE:-$0}"
ROMDIR="$(dirname "$(readlink -f "$SELF")")"
cd "$ROMDIR"
if [ -w "$ROMDIR" ]; then
    mkdir -p "$ROMDIR/mods"
    cp -a "$HERE/usr/bin/mods/." "$ROMDIR/mods/"
    chmod -R u+rwX "$ROMDIR/mods"
    # Seed only a missing ROM cache; retain the launcher rather than passing
    # a positional ROM that would skip its Mods screen.
    if [ ! -s "$ROMDIR/rom.cfg" ]; then
        for rom in "$ROMDIR"/*.nes "$ROMDIR"/*.NES; do
            [ -f "$rom" ] || continue
            printf '%s\n' "$rom" > "$ROMDIR/rom.cfg"
            break
        done
    fi
fi
exec "$HERE/usr/bin/SuperMarioBros2Recomp" --mods-root "$ROMDIR/mods" "$@"
SH
chmod 0755 "$APPDIR/AppRun"
if find "$APPDIR" -type f \( -iname '*.nes' -o -iname '*.sav' -o -iname '*.srm' \
    -o -name state.toml -o -name rom.cfg -o -name debug.ini \) | grep -q .; then
    echo 'Forbidden ROM or owner state in AppDir' >&2; exit 1
fi
IMAGE="$OUT/$APP-USA-NTSC-cycle-preview-linux-$VERSION-x86_64.AppImage"
[ ! -e "$IMAGE" ] || { echo "Refusing to overwrite $IMAGE" >&2; exit 1; }
ARCH=x86_64 "$TOOLS/appimagetool.AppImage" --appimage-extract-and-run "$APPDIR" "$IMAGE"
chmod 0755 "$IMAGE"
sha256sum "$IMAGE"
