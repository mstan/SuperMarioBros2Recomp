"""Stage approved runtime files only; package clean standard/widescreen Windows ZIPs."""
import argparse
import hashlib
import re
import shutil
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = 'SuperMarioBros2Recomp'
PACKAGE = 'super-mario-bros-2.enhancement.widescreen'
MANIFEST = f'packages/{PACKAGE}/1.0.0/manifest.toml'
ASSETS = [f'fonts/{name}.ttf' for name in (
    'LatoLatin-Bold', 'LatoLatin-Regular', 'NotoSansSymbols2-Regular', 'OpenMoji-black-glyf'
)] + [f'img/{name}.tga' for name in (
    'brand_mark', 'brand_nes', 'pad_nes', 'verdict_bad', 'verdict_none', 'verdict_ok', 'verdict_warn'
)] + ['img/flags.png']
LICENSES = {
    'LICENSE.txt': 'LICENSE',
    'licenses/nesrecomp.txt': 'nesrecomp/LICENSE',
    'licenses/recomp-ui.txt': 'recomp-ui/LICENSE',
    'licenses/SDL2.txt': 'nesrecomp/runner/external/SDL2/COPYING.txt',
    'licenses/imgui.txt': 'recomp-ui/src/third_party/imgui/LICENSE.txt',
}
PRESET = f'''format_version = 1
[[package]]
id = "{PACKAGE}"
version = "1.0.0"
[[feature]]
package_id = "{PACKAGE}"
id = "widescreen"
enabled = true
[feature.values]
aspect = "16-9"
hud = "edges"
enemy_activation = "viewport"
camera = "room-edges"
'''
README = '''Super Mario Bros. 2 (USA) - NESRecomp
====================================

Supply your own Super Mario Bros. 2 (USA), PRG0 ROM.
Required PRG+CHR payload CRC32: 57AC67AF. No ROM is included.
Open the game to select the ROM in the shared recomp-ui launcher.

Widescreen (Experimental) is available in Mods: adaptive Fit, 16:9, 21:9,
and 32:9; edge/native health placement; viewport/original enemy loading;
and optional camera anchoring at horizontal room edges.
The standard package starts with this mod disabled.
The widescreen Windows ZIP enables 16:9, viewport loading, edge health,
and room-edge anchoring through a release-authored Mods preset.

Subspace, jars and pause cards keep their original centered width.
Vertical rooms keep their authored width. Some enemy families retain
native capacity and behavior limits; full-game playtesting is ongoing.
Experimental mod savestates have no cross-version compatibility promise.
See WIDESCREEN.md for details. --widescreen off overrides saved mod settings.

Controls: arrows = D-pad, Z = A, X = B, Enter = Start, Backslash = Select.
F1-F12 load slots; Shift+F1-F12 save. Alt+Enter toggles fullscreen.
Gamepads and launcher-configurable bindings are supported.

Linux: chmod +x the AppImage, then run it. Built and tested on Ubuntu 24.04
x86_64; older distributions may need newer glibc. If FUSE is unavailable,
run with --appimage-extract-and-run. Keep the AppImage in a writable folder
for portable mod settings and saves. Graphics drivers remain system-provided.

Source: https://github.com/mstan/SuperMarioBros2Recomp
License: PolyForm Noncommercial 1.0.0; see LICENSE.txt and licenses/.
'''


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stage(build, dest, platform, widescreen=False):
    cache = (build / 'CMakeCache.txt').read_text()
    for flag in ('TRACE', 'STACK_TRACKING', 'POSTMORTEM_RINGS'):
        assert f'NESRECOMP_ENABLE_{flag}:BOOL=OFF' in cache, f'{flag} must be OFF'
    assert 'CMAKE_BUILD_TYPE:STRING=Release' in cache
    assert 'RECOMP_UI_ENABLE_MODS:BOOL=ON' in cache
    binary = APP + ('.exe' if platform == 'windows' else '')
    sources = {'keybinds.ini': ROOT / 'recomp-ui/keybinds.ini',
               'WIDESCREEN.md': ROOT / 'WIDESCREEN.md'}
    if platform == 'windows':
        sources[binary] = build / binary
        for dll in ('SDL2.dll', 'msvcp140.dll', 'vcruntime140.dll', 'vcruntime140_1.dll'):
            sources[dll] = build / dll
    else:
        # Preserve the ELF that linuxdeploy patched and stripped.
        assert (dest / binary).read_bytes()[:4] == b'\x7fELF'
    sources.update({f'assets/{name}': build / 'assets' / name for name in ASSETS})
    sources.update({name: ROOT / source for name, source in LICENSES.items()})
    sources[f'mods/{MANIFEST}'] = ROOT / 'mods/preloaded' / MANIFEST
    manifest = tomllib.loads(sources[f'mods/{MANIFEST}'].read_text())
    assert 'Experimental' in manifest['name']
    assert 'Experimental' in manifest['feature'][0]['name']
    assert manifest['feature'][0]['default_enabled'] is False
    # Linuxdeploy already installed the ELF; other files must come from this list.
    dest.mkdir(parents=True, exist_ok=True)
    for name, source in sources.items():
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    (dest / 'README.txt').write_text(README, encoding='utf-8', newline='\n')
    expected = set(sources) | {'README.txt', binary}
    if widescreen:
        (dest / 'mods/state.toml').write_text(PRESET, encoding='utf-8', newline='\n')
        expected.add('mods/state.toml')
    actual = {p.relative_to(dest).as_posix() for p in dest.rglob('*') if p.is_file()}
    assert actual == expected, f'Unexpected/missing release files: {actual ^ expected}'
    for name, source in sources.items():
        assert digest(source) == digest(dest / name), f'Copy differs: {name}'
    for name in expected:
        if Path(name).suffix in ('.txt', '.ini', '.toml', '.md'):
            content = (dest / name).read_text(encoding='utf-8')
            assert not re.search(r'(?im)(?:(?<![a-z])[a-z]:[\\/]|/(?:home|users|tmp)/)', content), name
    return expected


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--build', required=True, type=Path)
    ap.add_argument('--platform', choices=('windows', 'linux'), required=True)
    ap.add_argument('--out', default=ROOT / 'release', type=Path)
    ap.add_argument('--stage', type=Path, help='Linux AppDir/usr/bin (no archive)')
    args = ap.parse_args()
    build = args.build.resolve()
    if args.platform == 'linux':
        assert args.stage, 'Linux needs --stage AppDir/usr/bin'
        stage(build, args.stage.resolve(), 'linux')
        print('PASS clean Linux runtime payload')
        return
    args.out.mkdir(parents=True, exist_ok=True)
    for wide in (False, True):
        suffix = '-widescreen' if wide else ''
        dest = args.out / f'stage-windows{suffix}'
        dest.mkdir(exist_ok=False)
        expected = stage(build, dest, 'windows', wide)
        archive_path = args.out / f'{APP}{suffix}-windows-x64.zip'
        with zipfile.ZipFile(archive_path, 'x', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for name in sorted(expected):
                archive.write(dest / name, name)
        with zipfile.ZipFile(archive_path) as archive:
            assert set(archive.namelist()) == expected
            assert len(archive.namelist()) == len(expected)
            for name in expected:
                assert hashlib.sha256(archive.read(name)).hexdigest() == digest(dest / name)
        print(f'PASS {archive_path.name}: {len(expected)} approved files, SHA256 {digest(archive_path)}')


if __name__ == '__main__':
    main()
