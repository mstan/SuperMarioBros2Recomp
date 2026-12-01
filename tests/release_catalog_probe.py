"""Qualify packaged fresh defaults, saved Mods choices and replay recording.

Uses the game's own loopback API, hidden/muted windows and a disposable profile.
Finite guest-frame inputs replace elapsed startup or total-run kill cutoffs.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
import tomllib
import zipfile

APP = 'SuperMarioBros2Recomp'
WIDE = 'super-mario-bros-2.enhancement.widescreen'
COOP = 'super-mario-bros-2.coop'
REPLAY = 'nesrecomp.developer.replay'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--package', type=Path, required=True)
    ap.add_argument('--rom', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    package, out = args.package.resolve(), args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    if package.suffix.lower() == '.zip':
        with zipfile.ZipFile(package) as archive:
            names = archive.namelist()
            assert len(set(names)) == len(names)
            for name in names:
                target = (out / name).resolve()
                assert target.is_relative_to(out), name
                assert Path(name).suffix.lower() not in ('.nes', '.sav', '.srm', '.cycstate', '.cycreplay'), name
                assert Path(name).name not in ('state.toml', 'rom.cfg', 'config.ini', 'debug.ini'), name
            archive.extractall(out)
        command = [str(out / (APP + '.exe'))]
    else:
        image = out / package.name
        shutil.copy2(package, image)
        image.chmod(0o755)
        command = [str(image), '--appimage-extract-and-run']
    (out / 'config.ini').write_text('[Audio]\nEnabled=1\nVolume=0\n[Video]\nFullscreen=0\n')
    diagnostics = out / 'diagnostics'
    diagnostics.mkdir()
    route = out / 'fresh.input'
    route.write_text('0 -\n480 START\n482 -\n662 A\n664 -\n1564 RIGHT\n2088 UP\n2108 -\n')
    observed = {'package': package.name, 'sha256': hashlib.sha256(package.read_bytes()).hexdigest()}
    env = {k: v for k, v in os.environ.items() if not k.startswith(('NES_NET_', 'NES_RB_', 'RNET_SIM_', 'RNET_RB_'))}
    env.update(NESRECOMP_NO_LAUNCHER='1', SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy',
               NESRECOMP_REPLAY_DIR=str(diagnostics), NESRECOMP_DIAGNOSTICS_DIR=str(diagnostics))
    for key in ('LNG_SCRIPT', 'NESRECOMP_START_PAUSED', 'NESRECOMP_DEBUG_PORT'):
        env.pop(key, None)

    def run(tag, check):
        with socket.socket() as reserve:
            reserve.bind(('127.0.0.1', 0))
            port = reserve.getsockname()[1]
        argv = command + [str(args.rom.resolve()), '--hidden', '--no-save', '--config', str(out / 'config.ini'),
                          '--mods-root', str(out / 'mods'), '--tcp', str(port), '--exit-after', '4800']
        if tag == 'fresh':
            argv += ['--window-input', str(route)]
        with (out / (tag + '.log')).open('w') as log:
            process = subprocess.Popen(argv, cwd=out, env=env, stdout=log, stderr=subprocess.STDOUT,
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            while True:
                if process.poll() is not None:
                    raise RuntimeError((out / (tag + '.log')).read_text(errors='replace'))
                try:
                    connection = socket.create_connection(('127.0.0.1', port), timeout=.5)
                    break
                except (ConnectionRefusedError, socket.timeout):
                    time.sleep(.01)
            connection.settimeout(None)
            with connection, connection.makefile('rwb', buffering=0) as stream:
                seq = 0
                def cmd(name, **fields):
                    nonlocal seq
                    seq += 1
                    stream.write((json.dumps(dict(id=seq, cmd=name, **fields)) + '\n').encode())
                    response = json.loads(stream.readline())
                    assert response.get('ok'), response
                    return response
                try:
                    while cmd('state')['frame'] < 60:
                        time.sleep(.001)
                    check(cmd)
                finally:
                    if process.poll() is None:
                        cmd('quit')
            assert process.wait() == 0

    def fresh(cmd):
        manifests = {p.parent.parent.name: tomllib.loads(p.read_text()) for p in (out / 'mods/packages').glob('*/*/manifest.toml')}
        assert set(manifests) == {WIDE, COOP, REPLAY}, manifests.keys()
        assert manifests[WIDE]['feature'][0]['default_enabled'] is True
        assert manifests[REPLAY]['feature'][0]['default_enabled'] is True
        assert not manifests[COOP]['feature'][0]['default_enabled']
        observed['fresh_video'] = cmd('video')
        observed['fresh_widescreen'] = cmd('smb2_ws_state')
        observed['fresh_party'] = cmd('smb2_coop_state')
        assert observed['fresh_video']['mode'] == 'fit', observed
        assert observed['fresh_video']['width'] >= 426, ('Fresh Fit must open wide', observed)
        drawable = observed['fresh_video']['drawable']
        assert drawable[0] * 240 >= drawable[1] * 426, ('Fresh window must start wide', observed)
        assert observed['fresh_widescreen']['enabled'] == 1, observed
        assert not observed['fresh_party']['enabled'], observed
        while cmd('state')['frame'] < 2300:
            time.sleep(.001)
        gameplay = cmd('smb2_ws_state')
        observed['fresh_gameplay'] = gameplay
        assert gameplay['initialized'] and gameplay['horizontal'] and gameplay['terrain_samples'] > 0, gameplay
        assert gameplay['width'] >= 426 and not gameplay['terrain_errors'], gameplay
        cmd('screenshot', layer='picture', path=str(out / 'fresh-gameplay.png'))
        # Exercise the same provider commit used by the visible Mods controls.
        cmd('mod_feature', package=REPLAY, feature='replay-capture', enabled=False)
        cmd('mod_feature', package=WIDE, feature='widescreen', enabled=False)
        assert cmd('smb2_ws_state')['enabled'] == 0

    run('fresh', fresh)
    recorded = {p.name for p in diagnostics.glob('*.cycreplay')}
    assert recorded, 'Default-on Replay Capture did not record any input'
    state = out / 'mods/state.toml'
    saved = tomllib.loads(state.read_text())
    for package_id in (WIDE, REPLAY):
        assert next(f for f in saved['feature'] if f['package_id'] == package_id)['enabled'] is False
    # Seed an existing user's choices in this disposable profile. Fresh defaults
    # need not have written their option values; author explicit saved values.
    text = 'format_version = 1\n'
    for package_state in saved['package']:
        text += '\n[[package]]\nid = "{}"\nversion = "{}"\n'.format(package_state['id'], package_state['version'])
    for feature in saved['feature']:
        enabled = 'true' if feature['package_id'] == COOP else 'false'
        text += '\n[[feature]]\npackage_id = "{}"\nid = "{}"\nenabled = {}\n'.format(feature['package_id'], feature['id'], enabled)
        if feature['package_id'] == COOP:
            text += '[feature.values]\nplayers = "2"\nlocal-players = "2"\n'
        elif feature['package_id'] == WIDE:
            text += '[feature.values]\naspect = "21-9"\n'
    state.write_text(text)

    def saved_choices(cmd):
        observed['saved_widescreen'] = cmd('smb2_ws_state')
        observed['saved_party'] = cmd('smb2_coop_state')
        assert observed['saved_widescreen']['enabled'] == 0, observed
        assert observed['saved_party']['enabled'] and observed['saved_party']['players'] == 2, observed
        assert next(f for f in tomllib.loads(state.read_text())['feature'] if f['package_id'] == REPLAY)['enabled'] is False

    run('saved', saved_choices)
    # Party changes require a restart. Keep this release check on that contract.
    state.write_text(state.read_text().replace(
        f'package_id = "{COOP}"\nid = "coop"\nenabled = true',
        f'package_id = "{COOP}"\nid = "coop"\nenabled = false').replace(
        f'package_id = "{WIDE}"\nid = "widescreen"\nenabled = false',
        f'package_id = "{WIDE}"\nid = "widescreen"\nenabled = true'))
    def saved_aspect(cmd):
        observed['saved_aspect'] = cmd('video')
        assert observed['saved_aspect']['mode'] == '21:9', observed
    run('saved-aspect', saved_aspect)
    assert {p.name for p in diagnostics.glob('*.cycreplay')} == recorded, 'Saved recording-off choice was ignored'
    assert not list(out.glob('*.sav')) and not list(out.glob('*.srm'))
    (out / 'observed.json').write_text(json.dumps(observed, indent=2) + '\n')
    print('PASS packaged adaptive Fit, visible co-op/replay catalog, saved party/aspect/recording choices:', out)


if __name__ == '__main__':
    main()
