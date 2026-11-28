"""Stage approved runtime files only; package clean standard/widescreen Windows ZIPs."""
import argparse
import tempfile
import hashlib
import re
import shutil
import tomllib
import zipfile
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'nesrecomp/tools'))
from release_support import verify_zip, collect_licenses
APP = 'SuperMarioBros2Recomp'
PACKAGE = 'super-mario-bros-2.enhancement.widescreen'
MANIFEST = f'packages/{PACKAGE}/1.0.0/manifest.toml'
ASSETS = [f'fonts/{name}.ttf' for name in (
    'LatoLatin-Bold', 'LatoLatin-Regular', 'NotoSansSymbols2-Regular', 'OpenMoji-black-glyf'
)] + [f'img/{name}.tga' for name in (
    'brand_mark', 'brand_nes', 'pad_nes', 'verdict_bad', 'verdict_none', 'verdict_ok', 'verdict_warn'
)] + ['img/flags.png','img/boxart.tga']
LICENSES = {
    'LICENSE.txt': 'LICENSE',
    'PERMISSIONS.md': 'PERMISSIONS.md',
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
Fresh profiles enable adaptive Fit to screen. Explicit player choices are
preserved when updating. Disable Widescreen in Mods to use the stock picture.

Subspace, jars and pause cards keep their original centered width.
Vertical rooms keep their authored width. Some enemy families retain
native capacity and behavior limits; full-game playtesting is ongoing.
Experimental mod savestates have no cross-version compatibility promise.
See WIDESCREEN.md for details. --widescreen off overrides saved mod settings.

The cycle CPU is the default; the former backend remains a source-build option.
Legacy binary save states cannot transfer to cycle builds. Use F8/F9 for cycle
state save/load. These unpublished cycle preview archives are not a new release.

Controls: arrows = D-pad, Z = A, X = B, Enter = Start, Backslash = Select.
Escape = menu, F11 = fullscreen, F12 = screenshot, hold Tab = fast-forward.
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
    assert 'NESRECOMP_BACKEND:STRING=cycle' in cache, 'Package the cycle backend'
    def cached_path(name, fallback):
        match = re.search(r'^'+re.escape(name)+r':[^=]+=(.*)$',cache,re.MULTILINE)
        return Path(match[1].strip()) if match and match[1].strip() else fallback
    engine = cached_path('NESRECOMP_ROOT', ROOT/'nesrecomp')
    ui = cached_path('NESRECOMP_RECOMP_UI', ROOT/'recomp-ui')
    runtime = build/'Release' if (build/'Release'/f'{APP}.exe').is_file() else build
    if runtime == build:
        assert 'CMAKE_BUILD_TYPE:STRING=Release' in cache
    binary = APP + ('.exe' if platform == 'windows' else '')
    sources = {'CYCLE-MIGRATION.md': ROOT / 'CYCLE-MIGRATION.md',
               'WIDESCREEN.md': ROOT / 'WIDESCREEN.md'}
    if platform == 'windows':
        sources[binary] = runtime / binary
        for dll in ('SDL2.dll', 'msvcp140.dll', 'vcruntime140.dll', 'vcruntime140_1.dll'):
            sources[dll] = runtime / dll
    else:
        # Preserve the ELF that linuxdeploy patched and stripped.
        assert (dest / binary).read_bytes()[:4] == b'\x7fELF'
    sources.update({f'assets/{name}': runtime / 'assets' / name for name in ASSETS})
    for name, source in LICENSES.items():
        path = engine/source[len('nesrecomp/'):] if source.startswith('nesrecomp/') else ui/source[len('recomp-ui/'):] if source.startswith('recomp-ui/') else ROOT/source
        sources[name] = path
    sources[f'mods/{MANIFEST}'] = ROOT / 'mods/preloaded' / MANIFEST
    for package in ('nesrecomp.developer.replay','nesrecomp.twitch-chat'):
        name=f'mods/packages/{package}/1.0.0/manifest.toml'
        sources[name]=runtime/name
    manifest = tomllib.loads(sources[f'mods/{MANIFEST}'].read_text())
    assert 'Experimental' in manifest['name']
    assert 'Experimental' in manifest['feature'][0]['name']
    assert manifest['feature'][0]['default_enabled'] is True
    for package in ('nesrecomp.developer.replay','nesrecomp.twitch-chat'):
        profile=tomllib.loads(sources[f'mods/packages/{package}/1.0.0/manifest.toml'].read_text())
        assert str(profile['target'][0]['rom_crc32']).lower()==str(manifest['target'][0]['rom_crc32']).lower(), 'Framework package targets another original image'
    # Linuxdeploy already installed the ELF; other files must come from this list.
    dest.mkdir(parents=True, exist_ok=True)
    for name, source in sources.items():
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    (dest / 'README.txt').write_text(README, encoding='utf-8', newline='\n')
    expected = set(sources) | {'README.txt', binary}
    values=dict(re.findall(r'^([^:#=\r\n]+):[^=\r\n]+=([^\r\n]*)$',cache,re.MULTILINE))
    values.setdefault('NESRECOMP_ROOT',str(engine))
    values.setdefault('NESRECOMP_RECOMP_UI',str(ui))
    expected.update('licenses/'+name for name in collect_licenses(dest,values,ROOT))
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
    for wide in (False,):
        suffix = '-widescreen' if wide else ''
        with tempfile.TemporaryDirectory(prefix=f'stage-windows{suffix}-', dir=args.out) as folder:
            dest = Path(folder).resolve()
            assert dest.is_relative_to(args.out.resolve()), 'Unsafe staging cleanup path'
            expected = stage(build, dest, 'windows', wide)
            archive_path = args.out / f'{APP}{suffix}-USA-NTSC-cycle-preview-windows-x64.zip'
            with zipfile.ZipFile(archive_path, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
                for name in sorted(expected):
                    archive.write(dest / name, name)
            verify_zip(archive_path,{name:(dest/name).read_bytes() for name in expected})
        print(f'PASS {archive_path.name}: {len(expected)} approved files, SHA256 {digest(archive_path)}')


if __name__ == '__main__':
    main()
