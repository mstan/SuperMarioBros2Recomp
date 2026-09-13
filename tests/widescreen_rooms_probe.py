"""Owner F1 potion-door/F2 entrance regressions, in isolated runner processes.

Compares the prior centered renderer with the candidate; checks anchored native
pixels, guest RAM, room edges, Subspace's centered fallback, saved replay and Fit.
The final-page fixture changes Subspace return coordinates and lets the original
game redraw the destination. This checks rendering, not a route to the exit.
"""
import argparse
import json
from pathlib import Path
import re
import shutil
from PIL import Image
from widescreen_probe import Probe

SYMBOLS = {name: int(value, 16) for name, value in re.findall(
    r'#define SMB2_(\w+) (0x[0-9A-F]+)',
    (Path(__file__).resolve().parents[1] / 'smb2_symbols.h').read_text())}


def poke(p, name, value):
    p.cmd('write_ram', addr=f'{SYMBOLS[name]:04x}', val=f'{value:02x}')


def native_match(reference, candidate, names):
    for name in names:
        assert (reference / f'{name}.ram').read_bytes() == (candidate / f'{name}.ram').read_bytes(), (name, 'RAM')
        a = Image.open(reference / f'{name}.png').convert('RGB')
        b = Image.open(candidate / f'{name}.png').convert('RGB')
        sa = json.loads((reference / f'{name}.json').read_text())
        sb = json.loads((candidate / f'{name}.json').read_text())
        xa, xb = sa['native_x0'], sb['native_x0']
        for y in range(240):
            for x in range(8, 256):
                # HUD stays at screen x=16, independently of camera placement.
                if 48 <= y < 112 and (16 <= xa+x < 24 or 16 <= xb+x < 24):
                    continue
                assert a.getpixel((xa+x, y)) == b.getpixel((xb+x, y)), (candidate, name, x, y)


def run(args, name, aspect='32:9', camera='center', enemies='native', baseline=False, mods=False):
    extra = ['--widescreen-enemies', enemies]
    if not baseline:
        extra += ['--widescreen-camera', camera]
    options = {}
    if mods:
        extra = []
        options = dict(mods=args.mods, state=f'''format_version = 1
[[package]]
id = "super-mario-bros-2.enhancement.widescreen"
version = "1.0.0"
[[feature]]
package_id = "super-mario-bros-2.enhancement.widescreen"
id = "widescreen"
enabled = true
[feature.values]
aspect = "32-9"
hud = "edges"
enemy_activation = "{enemies}"
camera = "{camera}"
''')
    p = Probe(args.baseline if baseline else args.exe, args.rom, args.out/name,
              None if mods else aspect, args.port, extra=extra, **options)
    try:
        if aspect == 'fit':
            # Let the normal SDL loop apply the initial queued Fit resize
            # before loading a save with a much later frame counter.
            p.advance(480, resize=(1920, 540))
            assert p.cmd('smb2_ws_state')['width'] == 854
        p.cmd('load_state', path=args.f1.as_posix())
        p.advance(1); p.capture('door')
        p.advance(8, 8); p.advance(90)
        st = p.capture('subspace')
        assert p.ram()[SYMBOLS['InSubspaceOrJar']] == 2
        if not baseline: assert st['terrain_samples'] == 0
        im = Image.open(p.out/'subspace.png').convert('RGB')
        x0 = (im.width-256)//2
        assert im.crop((0, 0, x0, 240)).getbbox() is None
        assert im.crop((x0+256, 0, im.width, 240)).getbbox() is None
        inside = p.out/'inside.sav'
        p.cmd('save_state', path=inside.as_posix())
        p.advance(120); p.capture('subspace_wait')
        p.cmd('load_state', path=inside.as_posix())
        p.advance(120); p.capture('subspace_replay')
        assert (p.out/'subspace_wait.png').read_bytes() == (p.out/'subspace_replay.png').read_bytes()
        assert (p.out/'subspace_wait.ram').read_bytes() == (p.out/'subspace_replay.ram').read_bytes()
        p.advance(600); p.capture('exit')
        assert p.ram()[SYMBOLS['InSubspaceOrJar']] == 0

        p.cmd('load_state', path=args.f2.as_posix()); p.advance(1)
        st = p.capture('f2')
        if camera == 'room-edges':
            assert st['view_left'] == 0 and st['native_x0'] == 0, st
        for i in range(5):
            p.advance(50, 0x81 if i % 2 == 0 else 1); p.capture(f'walk{i}')
        saved = p.out/'replay.sav'
        p.cmd('save_state', path=saved.as_posix())
        p.advance(30, 1); p.capture('fresh')
        p.cmd('load_state', path=saved.as_posix()); p.advance(30, 1); p.capture('restored')
        assert (p.out/'fresh.ram').read_bytes() == (p.out/'restored.ram').read_bytes()
        assert (p.out/'fresh.png').read_bytes() == (p.out/'restored.png').read_bytes()

        # Use the original Subspace exit/redraw with a synthetic return camera
        # at the last page. Packed drawing boundaries are column:page nibbles.
        p.cmd('load_state', path=inside.as_posix())
        for field, value in [('ScreenBoundaryLeftHi_Backup', 9), ('PPUScrollXMirror_Backup', 0),
                             ('PPUScrollXHiMirror_Backup', 0), ('PlayerXHi_Backup', 9),
                             ('PlayerXLo_Backup', 120), ('BackgroundUpdateBoundaryBackward', 0xd8),
                             ('BackgroundUpdateBoundaryForward', 0x10), ('SubspaceTimer', 1)]:
            poke(p, field, value)
        p.advance(70); st = p.capture('right_edge')
        if camera == 'room-edges':
            assert st['camera'] == 2304 and st['view_left'] == 2560-st['width'], st
        if aspect == 'fit':
            for w, h, expected in [(1600, 900, 426), (2100, 900, 560), (1920, 540, 854), (640, 600, 256)]:
                p.advance(10, resize=(w, h)); st = p.capture(f'fit_{expected}')
                assert st['width'] == expected, st
                # At 256 the engine uses the native pass without invoking the
                # custom renderer, so its last-wide-frame camera is stale.
                if expected > 256: assert st['view_left'] == 2560-expected, st
        p.cmd('quit'); assert p.proc.wait(timeout=10) == 0
        assert 'DISPATCH MISS' not in (p.out/'runner.log').read_text(errors='replace')
    finally:
        p.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ('exe', 'baseline', 'rom', 'out', 'f1', 'f2', 'mods'):
        ap.add_argument('--'+key, type=Path, required=True)
    args = ap.parse_args(); args.port = 5490
    args.out = args.out.resolve(); args.out.mkdir(parents=True, exist_ok=False)
    for key in ('f1', 'f2'):
        dest = args.out/(key+'.sav'); shutil.copy2(getattr(args, key), dest); setattr(args, key, dest)
    run(args, 'before', enemies='viewport', baseline=True)
    run(args, 'centered', enemies='viewport')
    for path in (args.out/'before').glob('*'):
        if path.suffix in ('.png', '.ram'):
            assert path.read_bytes() == (args.out/'centered'/path.name).read_bytes(), ('centered A/B', path.name)
    run(args, 'native_centered')
    names = ['f2', *[f'walk{i}' for i in range(5)], 'fresh', 'right_edge']
    for aspect in ('16:9', '21:9', '32:9'):
        name = aspect.replace(':', '_'); run(args, name, aspect=aspect, camera='room-edges')
        native_match(args.out/'native_centered', args.out/name, names)
    run(args, 'fit', aspect='fit', camera='room-edges')
    run(args, 'viewport', camera='room-edges', enemies='viewport')
    run(args, 'mods', camera='room-edges', mods=True)
    native_match(args.out/'native_centered', args.out/'mods', names)
    print('PASS centered A/B, native pixels/RAM across anchors, Subspace fallback, replay, Fit and saved mod option')


if __name__ == '__main__':
    main()
