"""Stage approved runtime files and the complete supported Mods catalog."""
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
COOP_PACKAGE = 'super-mario-bros-2.coop'
COOP_MANIFEST = f'packages/{COOP_PACKAGE}/0.0.1/manifest.toml'
REPLAY_PACKAGE = 'nesrecomp.developer.replay'
REPLAY_MANIFEST = f'packages/{REPLAY_PACKAGE}/1.0.0/manifest.toml'
WINDOWS_DLLS = ('SDL2.dll', 'msvcp140.dll', 'vcruntime140.dll', 'vcruntime140_1.dll')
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
# Kept as a saved-choice fixture for the earlier widescreen parity probe.
# It is never installed in a release; manifest defaults seed fresh profiles.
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

In Mods, enable Co-op Development Preview and choose the whole party size.
For online play, also choose the number of players on this PC. Assign each
local player's keyboard or controller in Input settings, then use Netplay
to host or join. Each player selects an available character with their own
left/right and A. Shared selection and original game menus remain intact.
Offline play defaults to Shared camera (Fit to screen). Teammates follow
through doors after a short delay. Choose Split screen under Offline view
for separate room travel and a full 4:3 picture for each player. Online
players always have independent views. Fallen players' views follow the
first living player in seat order.

Widescreen (Experimental) starts enabled with adaptive Fit window for
single-player gameplay. Fixed 16:9, 21:9 and 32:9, health placement,
enemy loading and camera placement are available in Mods. Previously
saved choices take precedence.
No settings, ROM cache or save files are included in the package.

Subspace, jars and pause cards keep their original centered width.
Vertical rooms keep their authored width. Some enemy families retain
native capacity and behavior limits.
Experimental mod savestates have no cross-version compatibility promise.
See WIDESCREEN.md for details. --widescreen off overrides saved mod settings.

Replay Capture is a separate Mods feature, enabled by default. It records
inputs and checkpoints locally in diagnostics so a problem can be reproduced.
Its on/off choice is saved independently of co-op and widescreen. Session
logs also appear in diagnostics. Recordings and logs stay on your computer.
Replay capture pauses during online matches and resumes offline. Online
session logs and determinism digests remain available.

The cycle CPU is the default; the former backend remains a source-build option.
Use F8/F9 for current-build state save/load. Save states are build-specific;
native saved progress is separate. {qualification}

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


def stage(build, dest, platform, widescreen=False, *, version=None):
    cache = (build / 'CMakeCache.txt').read_text()
    assert 'NESRECOMP_BACKEND:STRING=cycle' in cache, 'Package the cycle backend'
    assert not re.search(r'^SMB2_COOP_NET_TEST_BOOT:BOOL=(?:ON|TRUE|1)\s*$',cache,re.MULTILINE), 'Never package a fixture-enabled QA target'
    def cached_path(name, fallback):
        match = re.search(r'^'+re.escape(name)+r':[^=]+=(.*)$',cache,re.MULTILINE)
        return Path(match[1].strip()) if match and match[1].strip() else fallback
    engine = cached_path('NESRECOMP_ROOT', ROOT/'nesrecomp')
    ui = cached_path('NESRECOMP_RECOMP_UI', ROOT/'recomp-ui')
    runtime = build/'Release' if (build/'Release'/f'{APP}.exe').is_file() else build
    if runtime == build:
        assert 'CMAKE_BUILD_TYPE:STRING=Release' in cache
    binary = APP + ('.exe' if platform == 'windows' else '')
    assert b'NET_TEST_BOOT preadmission_digest' not in (runtime / binary).read_bytes(), 'Never package a fixture-enabled QA binary'
    sources = {'CYCLE-MIGRATION.md': ROOT / 'CYCLE-MIGRATION.md',
               'WIDESCREEN.md': ROOT / 'WIDESCREEN.md'}
    if platform == 'windows':
        sources[binary] = runtime / binary
        for dll in WINDOWS_DLLS:
            sources[dll] = runtime / dll
    else:
        # Preserve the ELF that linuxdeploy patched and stripped.
        assert (dest / binary).read_bytes()[:4] == b'\x7fELF'
    sources.update({f'assets/{name}': runtime / 'assets' / name for name in ASSETS})
    for name, source in LICENSES.items():
        path = engine/source[len('nesrecomp/'):] if source.startswith('nesrecomp/') else ui/source[len('recomp-ui/'):] if source.startswith('recomp-ui/') else ROOT/source
        sources[name] = path
    # Source manifests supply game-specific features. The engine generates
    # its target-specific replay package next to the executable. Never copy
    # the runtime's mutable state.toml or an unreviewed third-party package.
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
    sources[f'mods/{COOP_MANIFEST}'] = ROOT / 'mods/preloaded' / COOP_MANIFEST
    wide = manifest
    coop = tomllib.loads(sources[f'mods/{COOP_MANIFEST}'].read_text())
    replay = tomllib.loads(sources[f'mods/{REPLAY_MANIFEST}'].read_text())
    assert next(o for o in wide['option'] if o['id'] == 'aspect')['default'] == 'fit'
    assert coop['feature'][0]['default_enabled'] is False
    assert replay['feature'][0]['default_enabled'] is True
    assert {o['id'] for o in coop['option']} >= {'players', 'local-players'}
    for manifest in (wide, coop):
        assert {'game_id': 'super-mario-bros-2-usa', 'rom_crc32': '57ac67af'} in manifest['target']
    if version:
        assert re.fullmatch(r'\d+\.\d+\.\d+', version), 'Use --version X.Y.Z'
        assert not any(word in name.lower() for name in (coop['name'], coop['feature'][0]['name']) for word in ('preview', 'development')), 'Complete campaign qualification and update the co-op catalog before a release'
        for setting in ('NESRECOMP_STARTUP_DIAGNOSTICS', 'NESRECOMP_ENABLE_NET', 'NESRECOMP_NET_ICE'):
            assert re.search(r'^' + setting + r':BOOL=(?:ON|TRUE|1)\s*$', cache, re.MULTILINE), f'Final releases require {setting}=ON'
        assert re.search(r'^NESRECOMP_GAME_VERSION:STRING=' + re.escape(version) + r'\s*$', cache, re.MULTILINE), 'Rebuild with matching NESRECOMP_GAME_VERSION'
        assert re.search(r'^NESRECOMP_BUILD_REVISION:STRING=[0-9a-f]{40}\s*$', cache, re.MULTILINE), 'Record NESRECOMP_BUILD_REVISION in the final build'
    # Linuxdeploy already installed the ELF; other files must come from this list.
    dest.mkdir(parents=True, exist_ok=True)
    for name, source in sources.items():
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    readme = README.replace('Co-op Development Preview', coop['name']).format(
        qualification=(f'Release {version}.' if version else
                       'Unpublished development preview; full campaign qualification is in progress.'))
    (dest / 'README.txt').write_text(readme, encoding='utf-8', newline='\n')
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
    ap.add_argument('--version', help='X.Y.Z, only after campaign qualification and final catalog labeling')
    args = ap.parse_args()
    build = args.build.resolve()
    if args.platform == 'linux':
        assert args.stage, 'Linux needs --stage AppDir/usr/bin'
        stage(build, args.stage.resolve(), 'linux', version=args.version)
        print('PASS clean Linux runtime payload')
        return
    args.out.mkdir(parents=True, exist_ok=True)
    label = f'-{args.version}' if args.version else '-USA-NTSC-cycle-preview'
    archive_path = args.out / f'{APP}{label}-windows-x64.zip'
    assert not archive_path.exists(), f'Refusing to overwrite {archive_path}'
    with tempfile.TemporaryDirectory(prefix='stage-windows-', dir=args.out) as folder:
        dest = Path(folder).resolve()
        assert dest.is_relative_to(args.out.resolve()), 'Unsafe staging cleanup path'
        expected = stage(build, dest, 'windows', version=args.version)
        with zipfile.ZipFile(archive_path, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for name in sorted(expected):
                archive.write(dest / name, name)
        verify_zip(archive_path, {name: (dest / name).read_bytes() for name in expected})
    print(f'PASS {archive_path.name}: {len(expected)} approved files, SHA256 {digest(archive_path)}')


if __name__ == '__main__':
    main()
