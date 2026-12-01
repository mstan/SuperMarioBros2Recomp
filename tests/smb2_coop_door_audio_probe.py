"""Check that audio and the shared camera switch rooms on the same handoff."""
import argparse
import json
from pathlib import Path

from smb2_coop_camera_probe import Game


def observe(game):
    return dict(frame=game.call('state')['frame'], view=game.view(), audio=game.call('smb2_coop_audio'))


def check(game, entrant):
    game.start()
    game.menu(True)
    source = game.view()['views'][0]['room']
    terrain = bytes.fromhex(game.call('smb2_coop_room', room=source, addr=0x6000, len=2400)['hex'])
    door = max(i for i, tile in enumerate(terrain) if tile in (0x50, 0x51, 0x52, 0x83))
    x = door % 16 * 16
    y = door // 240 * 240 + door % 240 // 16 * 16 - 16
    game.actor(3 - entrant, x=16, y=y, state=0, invulnerability=255)
    game.actor(entrant, x=x, y=y, state=0, invulnerability=255)
    # Clear the intro landing lock for the actors positioned by the fixture.
    game.call('write_ram', addr=0x41b, val=0)
    before = observe(game)
    game.menu(False)
    game.advance(8)
    game.action(entrant, 'up', 25)
    game.wait(lambda: game.view()['follow_ticks'] > 0, 180)
    game.menu(True)
    pending = observe(game)
    destination = game.world()['actors'][entrant - 1]['room']
    assert destination != source and pending['view']['follow_seat'] == entrant, pending
    game.capture('door-grace-period')
    game.menu(False)
    game.advance(85)
    game.menu(True)
    late = observe(game)
    assert late['view']['follow_ticks'] > 0, late
    game.menu(False)
    game.wait(lambda: not game.view()['follow_ticks'], 150)
    game.menu(True)
    arrived = observe(game)
    assert arrived['view']['views'][0]['room'] == destination, arrived
    assert all(actor['room'] == destination for actor in game.world()['actors'])
    game.capture('party-arrived')
    samples = dict(before=before, pending=pending, late=late, arrived=arrived)
    (game.out / 'observed.json').write_text(json.dumps(samples, indent=2) + '\n')
    visible_rooms = [sample['view']['views'][0]['room'] for sample in samples.values()]
    music_rooms = [sample['audio']['music_room'] for sample in samples.values()]
    assert visible_rooms == [source, source, source, destination], samples
    assert music_rooms == visible_rooms, samples
    for sample in samples.values():
        audio = sample['audio']
        assert audio['active'] and audio['failures'] == 0, sample
        assert [voice['room'] for voice in audio['voices']] == [audio['music_room']], sample
        assert audio['frames'] - before['audio']['frames'] == sample['frame'] - before['frame'], sample
    print(f"PASS P{entrant} door, visible rooms {visible_rooms}, music rooms {music_rooms}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('exe', 'rom', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    for entrant in (1, 2):
        game = Game(args, f'shared-p{entrant}', players=2)
        try:
            check(game, entrant)
        finally:
            game.close()


if __name__ == '__main__':
    main()
