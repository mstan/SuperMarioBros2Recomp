"""Reproduce Mario carrying Luigi and verify weight-bearing without riding."""
import argparse
import json
from pathlib import Path
import struct
import zlib

from smb2_coop_camera_probe import Game


def sprite_gap(path, x, y0, y1):
    """Measure empty rows between bodies on the opening room's black backdrop."""
    png = path.read_bytes()
    width, height, depth, color = struct.unpack_from('>IIBB', png, 16)
    assert (depth, color) == (8, 2) and 0 <= y0 < y1 <= height and 0 <= x <= width-16
    # The game's screenshot writer emits one RGB IDAT with filter zero.
    size, kind = struct.unpack_from('>I4s', png, 33)
    assert kind == b'IDAT'
    data = zlib.decompress(png[41:41+size])
    stride = 1+width*3
    rows = []
    for y in range(y0, y1):
        start = y*stride
        assert not data[start]
        if any(data[start+1+3*x:start+1+3*(x+16)]):
            rows.append(y)
    assert len(rows) >= 32 and rows[-1]-rows[0] >= 31, rows
    return max(b-a-1 for a, b in zip(rows, rows[1:]))


def settle_stack(game, upper):
    game.menu(True)
    world = game.world()
    room = world['actors'][0]['room']
    terrain = bytes.fromhex(game.call('smb2_coop_room', room=room, addr=0x6000, len=960)['hex'])
    def tile(y, column):
        return terrain[y//240*240+y%240//16*16+column]
    def open_above(y, column):
        return all(value < (0x18, 0x69, 0x98, 0xd5)[value >> 6]
                   for value in (tile(y-16*row, column) for row in range(1, 5)))
    floor = next(y for y in range(944, 800, -16) if all(
        tile(y, col) >= (0x12, 0x60, 0x91, 0xca)[tile(y, col) >> 6] and open_above(y, col)
        for col in (0, 1)))
    for enemy in game.call('smb2_coop_objects', room=room)['objects']:
        if enemy['type'] < 0x32:
            game.call('smb2_coop_object', room=room, slot=enemy['slot'], state=0)
    for seat in (1, 2):
        game.actor(seat, x=16, y=floor-32-(32 if seat == upper else 0), state=0, health=31, invulnerability=0)
    # Positioning at the bottom skips the initial locked spawn animation.
    game.call('write_ram', addr=0x41b, val=0)
    game.menu(False)
    game.advance(10)
    game.wait(lambda: game.world()['links'][upper-1]['standing_on'] == 3-upper, 45)
    return floor


def check_carry(game, measure_only):
    floor = settle_stack(game, upper=1)
    game.action(1, 'b')
    game.wait(lambda: game.world()['links'][0]['carrying'] == 2, 45)
    game.advance(60)
    game.menu(True)
    world, view = game.world(), game.view()['views'][0]
    mario, luigi = world['actors']
    assert (mario['character'], luigi['character']) == (0, 3)
    assert world['links'][1]['held_by'] == 1 and mario['x'] == luigi['x'], world
    game.capture('mario-carrying-luigi')
    gap = sprite_gap(game.out/'mario-carrying-luigi.png', mario['x']-view['x'],
                     luigi['y']-view['y']-8, floor-view['y'])
    (game.out/'carry.json').write_text(json.dumps(dict(gap=gap, world=world, view=view), indent=2))
    print(f'Mario carrying Luigi: {gap} blank rows between sprites', flush=True)
    if not measure_only:
        assert gap <= 1


def check_standing(game):
    floor = settle_stack(game, upper=2)
    ground, rider = game.world()['actors']
    game.action(1, 'a', 24)
    start = game.call('state')['frame']
    while game.call('state')['frame'] < start+20:
        world = game.world()
        assert world['actors'][0]['y'] == ground['y'] and world['links'][1]['standing_on'] == 1, world
    game.action(1, 'left', 38)
    moved = game.wait(lambda: game.world() if game.world()['actors'][0]['x'] < ground['x']-4 else None, 50)
    assert moved['actors'][1]['x'] == rider['x']
    fallen = game.wait(lambda: game.world() if game.world()['actors'][1]['y'] > rider['y']+8 else None, 60)
    assert fallen['actors'][1]['x'] == rider['x'] and not fallen['links'][1]['standing_on'], fallen
    game.advance(35)
    game.action(1, 'a')
    game.wait(lambda: game.world()['actors'][0]['y'] < floor-36, 35)
    return dict(standing=[ground, rider], walked=moved, dropped=fallen)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('exe', 'rom', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--measure-only', action='store_true', help='Record the carry gap without requiring the fix')
    args = parser.parse_args()
    game = Game(args, 'shared', players=2)
    try:
        game.start()
        check_carry(game, args.measure_only)
    finally:
        game.close()
    if not args.measure_only:
        game = Game(args, 'split', players=2)
        try:
            game.start()
            result = check_standing(game)
            (game.out/'standing.json').write_text(json.dumps(result, indent=2))
        finally:
            game.close()
        print('PASS walking beneath a stationary teammate, no jump under load, fall on separation, jump after release')


if __name__ == '__main__':
    main()
