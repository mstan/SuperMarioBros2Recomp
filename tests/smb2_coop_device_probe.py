"""Qualify saved controller ownership through a real SDL virtual controller.

Exercise each of four seats in the running game, including a restart from its
saved profile. This checks the real SDL device/binding path, rather than the
logical-action override. It does not claim physical-controller qualification.
"""
import argparse, atexit, configparser, hashlib, json, os, shutil, socket, subprocess, time
from pathlib import Path

ap = argparse.ArgumentParser(description=__doc__)
for name in ('exe', 'rom', 'out', 'checkpoint'):
    ap.add_argument('--' + name, type=Path, required=True)
ap.add_argument('--widescreen', choices=('fit', '16:9', '21:9', '32:9'), default='16:9')
args = ap.parse_args()
exe, rom, out = args.exe.resolve(), args.rom.resolve(), args.out.resolve()
out.mkdir(parents=True, exist_ok=False)
shutil.copytree(exe.parent / 'mods/packages', out / 'mods/packages')
env = {k: v for k, v in os.environ.items() if not k.startswith(('NES_NET_', 'NES_RB_', 'RNET_SIM_', 'RNET_RB_'))}
env.update(NESRECOMP_NO_LAUNCHER='1', SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy')
observed = {}

def profile(path, seat=0, guid=''):
    path.write_text('[Audio]\nEnabled=1\nVolume=0\n[Display]\nFullscreen=0\n[Input]\n' +
        ''.join(f'Player{p}Source={2 if p == seat else 0}\nPlayer{p}Device={guid if p == seat else ""}\n' for p in range(1, 5)))

class Game:
    def __init__(self, name, config):
        self.directory = out / name
        self.directory.mkdir()
        self.log = (self.directory / 'run.log').open('w')
        with socket.socket() as reserve:
            reserve.bind(('127.0.0.1', 0))
            port = reserve.getsockname()[1]
        local_env = dict(env, NESRECOMP_REPLAY_DIR=str(self.directory / 'diagnostics'))
        self.p = subprocess.Popen([str(exe), str(rom), '--coop-players', '4', '--tcp', str(port),
            '--widescreen', args.widescreen,
            '--hidden', '--no-save', '--config', str(config), '--mods-root', str(out / 'mods'),
            '--exit-after', '24000'], cwd=self.directory, env=local_env, stdout=self.log,
            stderr=subprocess.STDOUT, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        print('test-owned SDL input PID', self.p.pid, name, flush=True)
        while True:
            if self.p.poll() is not None:
                raise RuntimeError((self.directory / 'run.log').read_text())
            try:
                self.socket = socket.create_connection(('127.0.0.1', port), timeout=.5)
                break
            except (ConnectionRefusedError, socket.timeout):
                time.sleep(.01)
        self.socket.settimeout(None)
        self.stream = self.socket.makefile('rwb', buffering=0)
        self.seq = 0
        atexit.register(self.close)
        self.cmd('menu', open=True)
    def cmd(self, command, **kw):
        self.seq += 1
        self.stream.write((json.dumps(dict(id=self.seq, cmd=command, **kw)) + '\n').encode())
        raw = self.stream.readline()
        if not raw:
            raise RuntimeError('Owned SDL input game closed TCP')
        result = json.loads(raw)
        assert result.get('ok'), result
        return result
    def advance(self, frames):
        target = self.cmd('state')['frame'] + frames
        while self.cmd('state')['frame'] < target:
            time.sleep(.001)
    def close(self):
        if self.p.poll() is None:
            self.cmd('quit')
        self.p.wait()
        self.log.close()
        atexit.unregister(self.close)

config = out / 'discovery.ini'
profile(config)
g = Game('discovery', config)
before = g.cmd('state')['pads']
g.cmd('pad', buttons='dpright', frames=1)
after = g.cmd('state')['pads']
assert len(after) == len(before) + 1, (before, after)
guid = after[-1]['guid']
assert guid and all(p['guid'] != guid for p in before), ('Virtual controller GUID must be distinct', before, after)
observed['device_discovery'] = dict(before=before, after=after, virtual_guid=guid)
g.close()

for seat in range(1, 5):
    config = out / f'player{seat}.ini'
    profile(config, seat, guid)
    for restart in (False, True):
        name = f'player{seat}' + ('-restart' if restart else '')
        g = Game(name, config)
        g.cmd('load_state', path=str(args.checkpoint.resolve()))
        g.cmd('pad', buttons='dpright', frames=1)
        assert g.cmd('state')['pads'][-1]['guid'] == guid
        g.cmd('menu', open=False)
        g.advance(8)  # Release the menu's held-input suppression before a fresh press.
        g.cmd('pad', buttons='dpright', frames=60)
        g.advance(6)
        w = g.cmd('smb2_coop_world')
        assert not w['failures'] and len(w['actors']) == 4, w
        assert [a['buttons'] for a in w['actors']] == [int(p == seat) for p in range(1, 5)], w
        observed[name] = dict(state=g.cmd('state'), world=w)
        g.cmd('pad', buttons='dpright', frames=1)
        g.advance(4)
        released = g.cmd('smb2_coop_world')
        assert [a['buttons'] for a in released['actors']] == [0] * 4, released
        g.close()
        saved = configparser.ConfigParser()
        saved.read(config)
        assert all(saved.getint('Input', f'Player{p}Source') == (2 if p == seat else 0) for p in range(1, 5))
        assert saved.get('Input', f'Player{seat}Device') == guid
    print('PASS native SDL controller ownership and saved restart for player', seat, flush=True)
(out / 'observed.json').write_text(json.dumps(observed, indent=2))
(out / 'passed.json').write_text(json.dumps(dict(passed=True,
    binary_sha256=hashlib.sha256(exe.read_bytes()).hexdigest(),
    checkpoint_sha256=hashlib.sha256(args.checkpoint.read_bytes()).hexdigest(),
    scope='Real SDL virtual-controller binding, held release and per-seat isolation for all four seats before and after saved-profile restart'), indent=2))
