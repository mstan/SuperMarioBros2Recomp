"""Exercise extracted Windows ZIPs / Linux AppImage, Mods presets and native pause."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib
import zipfile

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from package_release import APP, MANIFEST, PRESET

STOCK_ROUTE = '''TURBO ON
WAIT 480
SCREENSHOT title.png
HOLD START
WAIT 2
RELEASE START
WAIT 180
SCREENSHOT select.png
HOLD A
WAIT 2
RELEASE A
WAIT 900
SCREENSHOT stage_start.png
SAVE_STATE stage_start.sav
HOLD RIGHT
WAIT 180
HOLD B
WAIT 4
RELEASE B
WAIT 240
SCREENSHOT basic_play.png
SAVE_STATE basic_play.sav
RELEASE RIGHT
WAIT 60
'''
ROOM_ROUTE = '''TURBO ON
WAIT 481
HOLD START
WAIT 3
RELEASE START
WAIT 181
HOLD A
WAIT 3
RELEASE A
WAIT 901
HOLD RIGHT
WAIT 525
RELEASE RIGHT
HOLD UP
WAIT 21
RELEASE UP
WAIT 151
SCREENSHOT area.png
HOLD START
WAIT 3
RELEASE START
WAIT 61
SCREENSHOT pause.png
SAVE_STATE pause.sav
WAIT 2
HOLD START
WAIT 3
RELEASE START
WAIT 61
SCREENSHOT resumed.png
WAIT 2
LOAD_STATE pause.sav
WAIT 2
HOLD START
WAIT 3
RELEASE START
WAIT 61
SCREENSHOT replay.png
WAIT 2
'''


def run(directory, command, rom, route, tag, extra=()):
    lines = []
    for line in route.splitlines():
        if line.startswith(('SCREENSHOT ', 'SAVE_STATE ', 'LOAD_STATE ')):
            op, name = line.split()
            line = f'{op} {(directory / name).as_posix()}'
        lines.append(line)
    script = directory / f'{tag}.script'
    script.write_text('\n'.join(lines) + '\n')
    env = dict(os.environ, NESRECOMP_NO_LAUNCHER='1', SDL_AUDIODRIVER='dummy')
    for key in ('NESRECOMP_START_PAUSED', 'NESRECOMP_COSIM_HASH', 'NESRECOMP_FALLBACK_LOG', 'LNG_SCRIPT'):
        env.pop(key, None)
    with (directory / f'{tag}.log').open('w') as log:
        subprocess.run([*command, str(rom), '--smoke', '4000', '--smoke-interval', '10',
                        '--smoke-output', str(directory / f'{tag}.json'), '--script', str(script), *extra],
                       cwd=directory, env=env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=90)
    result = json.loads((directory / f'{tag}.json').read_text())
    assert result['dispatch_miss_count'] == 0
    assert 'TCP server listening' not in (directory / f'{tag}.log').read_text(errors='replace')
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    source = ap.add_mutually_exclusive_group(required=True)
    source.add_argument('--windows-release', type=Path)
    source.add_argument('--appimage', type=Path)
    ap.add_argument('--rom', type=Path, required=True)
    ap.add_argument('--baseline', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--compare', type=Path, help='Other platform results')
    args = ap.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    results = {}
    for name, preset, extra in (
        ('stock', False, []), ('preset', True, []),
        ('explicit', False, ['--widescreen', '16:9', '--widescreen-camera', 'room-edges']),
        ('override', True, ['--widescreen', 'off']),
    ):
        directory = out / name
        directory.mkdir()
        if args.windows_release:
            suffix = '-widescreen' if preset else ''
            with zipfile.ZipFile(args.windows_release / f'{APP}{suffix}-windows-x64.zip') as archive:
                assert not any(n.endswith(('.nes', '.sav', '.srm')) or n == 'rom.cfg' for n in archive.namelist())
                archive.extractall(directory)
            assert (directory / f'mods/{MANIFEST}').exists()
            command = [str(directory / f'{APP}.exe')]
        else:
            image = directory / args.appimage.name
            shutil.copy2(args.appimage, image)
            image.chmod(0o755)
            command = [str(image), '--appimage-extract-and-run']
            if preset:
                (directory / 'mods').mkdir()
                (directory / 'mods/state.toml').write_text(PRESET)
        results[name] = run(directory, command, args.rom.resolve(), STOCK_ROUTE, 'stock_route', extra)
        assert results[name]['frames_run'] == 2039
        state = directory / 'mods/state.toml'
        if preset:
            assert tomllib.loads(state.read_text()) == tomllib.loads(PRESET)
        else:
            assert not state.exists() or not any(f.get('enabled') for f in tomllib.loads(state.read_text()).get('feature', []))
        assert Image.open(directory / 'basic_play.png').width == (256 if name in ('stock', 'override') else 426)
        # The same portable package must also enter a horizontal room, show
        # the native pause card and replay a saved pause deterministically.
        run(directory, command, args.rom.resolve(), ROOM_ROUTE, 'room_route', extra)
        for a, b in (('resumed', 'replay'),):
            assert Image.open(directory / f'{a}.png').tobytes() == Image.open(directory / f'{b}.png').tobytes()
        if name not in ('stock', 'override'):
            im = Image.open(directory / 'pause.png').convert('RGB')
            x0 = (im.width - 256) // 2
            assert im.crop((0, 0, x0, 240)).getbbox() is None
            assert im.crop((x0+256, 0, im.width, 240)).getbbox() is None
        if args.compare:
            other = args.compare / name
            for tag in ('stock_route', 'room_route'):
                assert json.loads((directory / f'{tag}.json').read_text())['frame_hashes'] == json.loads((other / f'{tag}.json').read_text())['frame_hashes'], (name, tag)
            for shot in ('basic_play', 'area', 'pause', 'resumed', 'replay'):
                a = Image.open(directory / f'{shot}.png').convert('RGB')
                b = Image.open(other / f'{shot}.png').convert('RGB')
                assert a.size == b.size and a.tobytes() == b.tobytes(), (name, shot)
        print('PASS packaged', name, 'stock route, horizontal room, pause/replay', flush=True)
    assert results['stock']['frame_hashes'] == results['override']['frame_hashes']
    assert results['stock']['frame_hashes'] == json.loads(args.baseline.read_text())['frame_hashes']
    assert results['preset']['frame_hashes'] == results['explicit']['frame_hashes']
    for name in ('stock', 'override', 'preset', 'explicit'):
        im = Image.open(out / name / 'pause.png').convert('RGB')
        x0 = (im.width - 256) // 2
        card = im.crop((x0, 0, x0+256, 240))
        reference = Image.open(out / 'stock/pause.png').convert('RGB')
        # PAUSE blinks using guest timing, which can differ with extra actors.
        # Compare the rest of the native card and check its black padding above.
        for picture in (card, reference):
            ImageDraw.Draw(picture).rectangle((96, 112, 151, 135), fill=(0, 0, 0))
        assert card.tobytes() == reference.tobytes(), (name, 'native pause card')
    print('PASS 204/204 baseline hashes; release presets and native pause; cross-platform comparison:', bool(args.compare), flush=True)


if __name__ == '__main__':
    main()
