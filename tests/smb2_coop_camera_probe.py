"""Exercise saved offline cameras, native room travel and fallen-seat views."""
import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time


class Game:
    def __init__(self, args, mode, players=3):
        self.players = players
        self.out = args.out.resolve() / mode
        self.out.mkdir(parents=True, exist_ok=False)
        exe = args.exe.resolve()
        shutil.copytree(exe.parent / 'mods/packages', self.out / 'mods/packages')
        (self.out / 'mods/state.toml').write_text(
            'format_version = 1\n[[feature]]\npackage_id = "super-mario-bros-2.coop"\n'
            f'id = "coop"\nenabled = true\n[feature.values]\nplayers = "{players}"\n'
            + ('offline-view = "split"\n' if mode == 'split' else ''))
        config = self.out / 'config.ini'
        config.write_text('[Audio]\nEnabled=1\nVolume=0\n[Display]\nFullscreen=0\n')
        env = {k: v for k, v in os.environ.items() if not k.startswith(('NES_NET_', 'NES_RB_', 'NES_LOBBY_', 'RNET_'))}
        env.update(NESRECOMP_NO_LAUNCHER='1', SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy',
                   NESRECOMP_REPLAY_DIR=str(self.out / 'diagnostics'))
        with socket.socket() as reserved:
            reserved.bind(('127.0.0.1', 0))
            port = reserved.getsockname()[1]
        log_path = self.out / 'run.log'
        with log_path.open('w') as log:
            self.process = subprocess.Popen(
                [str(exe), str(args.rom.resolve()), '--hidden', '--no-save', '--exit-after', '12000',
                 '--tcp', str(port), '--config', str(config), '--mods-root', str(self.out / 'mods')],
                cwd=self.out, env=env, stdout=log, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        while True:
            if self.process.poll() is not None:
                raise RuntimeError(log_path.read_text(errors='replace'))
            try:
                self.connection = socket.create_connection(('127.0.0.1', port), timeout=.5)
                break
            except (ConnectionRefusedError, TimeoutError):
                time.sleep(.01)
        self.connection.settimeout(None)
        self.stream = self.connection.makefile('rwb', buffering=0)
        self.seq = 0

    def call(self, command, **fields):
        self.seq += 1
        self.stream.write((json.dumps(dict(cmd=command, id=self.seq, **fields)) + '\n').encode())
        reply = json.loads(self.stream.readline())
        assert reply.pop('ok') and reply.pop('id') == self.seq, reply
        return reply

    def close(self):
        if self.process.poll() is None:
            self.call('quit')
        self.stream.close()
        self.connection.close()
        assert self.process.wait() == 0

    def world(self):
        world = self.call('smb2_coop_world')
        assert not world['failures'], world
        return world

    def view(self):
        return self.call('smb2_coop_view')

    def wait(self, predicate, frames):
        end = self.call('state')['frame'] + frames
        while self.call('state')['frame'] < end:
            value = predicate()
            if value:
                return value
            time.sleep(.001)
        raise AssertionError((self.view(), self.world()))

    def advance(self, frames):
        finish = self.call('state')['frame'] + frames
        self.wait(lambda: self.call('state')['frame'] >= finish, frames + 30)

    def actor(self, seat, **fields):
        return self.call('smb2_coop_actor', player=seat, **fields)

    def action(self, seat, name, frames=8):
        self.call('action', player=seat, name=name, frames=frames)

    def menu(self, open_):
        self.call('menu', open=open_)

    def start(self):
        self.advance(180)
        self.action(1, 'start')
        self.advance(120)
        for seat in range(1, self.players+1):
            self.action(seat, 'a')
            self.advance(80)
        self.wait(lambda: self.world()['ready'], 1000)

    def capture(self, name):
        self.call('screenshot', layer='picture', path=str(self.out / (name + '.png')))


def shared(game):
    initial = game.view()
    assert initial['shared'] and len(initial['views']) == 1
    game.call('window_size', w=768, h=720)
    game.wait(lambda: game.view()['width'] == 256, 60)
    game.menu(True)
    world = game.world()
    source = world['actors'][0]['room']
    terrain = bytes.fromhex(game.call('smb2_coop_room', room=source, addr=0x6000, len=2400)['hex'])
    door = max(i for i, tile in enumerate(terrain) if tile in (0x50, 0x51, 0x52, 0x83))
    x, y = door % 16 * 16, door // 240 * 240 + door % 240 // 16 * 16 - 16
    game.actor(2, x=x, y=y, state=0, invulnerability=255)
    game.menu(False)
    game.advance(8)
    game.action(2, 'up', 25)
    game.wait(lambda: game.view()['follow_ticks'] > 0, 180)
    game.menu(True)
    pending = game.view()
    before = game.world()
    destination = before['actors'][1]['room']
    assert pending['follow_seat'] == 2 and pending['follow_ticks'] > 130, pending
    assert pending['views'][0]['room'] == source and destination != source
    assert [actor['room'] for actor in before['actors']] == [source, destination, source]
    path = str(game.out / 'door-delay.cycstate')
    game.call('save_state', path=path)
    game.call('load_state', path=path)
    assert game.view() == pending
    game.menu(False)
    game.advance(12)
    game.action(3, 'left', 18)
    game.wait(lambda: game.world()['actors'][2]['buttons'] & 2, 35)
    game.advance(40)
    assert game.view()['follow_ticks'] > 0 and game.world()['actors'][2]['room'] == source
    joined = game.wait(lambda: game.world() if not game.view()['follow_ticks'] else None, 150)
    assert [actor['room'] for actor in joined['actors']] == [destination] * 3, joined
    assert [actor['character'] for actor in joined['actors']] == [0, 3, 2]
    assert game.view()['views'][0]['room'] == destination
    game.capture('group-arrived')
    edge, carried = edge_and_carry(game, destination)
    return dict(initial=initial, pending=pending, joined=joined, edge=edge, carried=carried)


def edge_and_carry(game, room):
    game.menu(True)
    terrain = bytes.fromhex(game.call('smb2_coop_room', room=room, addr=0x6000, len=2400)['hex'])
    horizontal = game.call('smb2_coop_room', room=room, addr=0xec, len=1)['hex']
    assert horizontal == '01'

    def solid(tile, thresholds):
        return tile >= thresholds[tile >> 6]

    floors = {}
    for offset, tile in enumerate(terrain):
        if offset % 240 < 64 or not solid(tile, (0x12, 0x60, 0x91, 0xca)) or tile == 0x1a:
            continue
        if any(solid(terrain[offset - row*16], (0x18, 0x69, 0x98, 0xd5)) for row in (1, 2, 3, 4)):
            continue
        x = (offset // 240)*256 + (offset % 16)*16
        floors[x] = (offset % 240)//16*16 - 32
    span = game.view()['width'] - 32
    left = next(x for x in sorted(floors) if x >= 64 and all(
        k in floors and floors[k] == floors[x] for k in (x+16, x+32))
        and all(k in floors and floors[k] == floors[x+span] for k in (x+span, x+span+16, x+span+32)))
    right = left + span
    for seat, x in ((1, left), (2, right), (3, right-16 if right-16 in floors else right)):
        game.actor(seat, x=x, y=floors[x], state=0, invulnerability=255)
    game.menu(False)
    game.advance(8)
    before = game.view()
    game.action(2, 'right', 36)
    game.advance(20)
    blocked = game.world()
    assert blocked['actors'][1]['x'] == right and blocked['actors'][1]['buttons'] & 1, blocked
    assert game.view()['views'][0]['x'] == before['views'][0]['x']
    game.action(1, 'right', 32)
    game.wait(lambda: game.view()['views'][0]['x'] > before['views'][0]['x'] + 8, 40)
    game.action(2, 'right', 40)
    game.wait(lambda: game.world()['actors'][1]['x'] > right, 60)

    game.menu(True)
    game.action(1, 'right', 1)
    game.action(2, 'right', 1)
    # Remove already activated enemies near the pose so native contact can't
    # interrupt the lift or hide the body in the screenshot.
    for enemy in game.call('smb2_coop_objects', room=room)['objects']:
        if enemy['type'] < 0x32 and abs(enemy['x']-(left+16)) < 128:
            game.call('smb2_coop_object', room=room, slot=enemy['slot'], state=0)
    game.actor(1, x=left+16, y=floors[left], state=0, health=31, invulnerability=0)
    game.actor(2, x=left+16, y=floors[left]-32, state=0, health=31, invulnerability=0)
    game.actor(3, x=right, y=floors[right], state=0, invulnerability=255)
    game.menu(False)
    game.advance(8)
    game.wait(lambda: game.world()['links'][1]['standing_on'] == 1, 30)
    game.action(2, 'b')
    game.wait(lambda: game.world()['links'][1]['carrying'] == 1, 35)
    game.advance(14)
    game.menu(True)
    carried = game.world()
    assert carried['links'][0]['held_by'] == 2 and carried['links'][1]['carrying'] == 1, carried
    game.capture('teammate-held')
    game.menu(False)
    game.advance(8)
    game.action(2, 'b')
    game.wait(lambda: not game.world()['links'][0]['held_by'], 30)
    return blocked, carried


def split(game):
    game.menu(True)
    game.actor(2, area=1, x=120, y=80, state=0, invulnerability=255)
    game.actor(3, area=2, x=120, y=80, state=0, invulnerability=255)
    initial = game.view()
    assert not initial['shared'] and (initial['width'], initial['height']) == (640, 480)
    assert len({view['room'] for view in initial['views']}) == 3
    game.actor(3, state=7)
    assert [view['target'] for view in game.view()['views']] == [1, 2, 1]
    game.actor(3, state=0)
    game.actor(1, state=7)
    assert [view['target'] for view in game.view()['views']] == [2, 2, 3]
    game.actor(2, state=7)
    last = game.view()
    assert [view['target'] for view in last['views']] == [3, 3, 3], last
    game.capture('last-survivor')
    return dict(initial=initial, last=last)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('exe', 'rom', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    results = {}
    for case in (shared, split):
        game = Game(args, case.__name__)
        try:
            game.start()
            results[case.__name__] = case(game)
        finally:
            game.close()
    (args.out / 'observed.json').write_text(json.dumps(results, indent=2))
    print('PASS shared Fit, native delayed party travel, saved split and living camera priority')


if __name__ == '__main__':
    main()
