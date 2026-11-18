"""Native authored bomb terrain and jar-generator co-op acceptance cases.

Finite guest-frame scenarios, isolated muted profiles, game TCP only. Stage,
positions and protection are QA setup; native spawn/destruction handlers must
produce the asserted result. No desktop automation or elapsed-time kill caps.
"""
import argparse, atexit, hashlib, json, os, re, shutil, socket, subprocess, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SYMBOLS = {k: int(v, 0) for k, v in re.findall(r'#define SMB2_(\w+) (0x[0-9A-F]+|[0-9]+)', (ROOT/'smb2_symbols.h').read_text())}
ap = argparse.ArgumentParser(description=__doc__)
for flag in ('exe', 'rom', 'out'):
    ap.add_argument('--'+flag, type=Path, required=True)
ap.add_argument('--case', choices=('generators', 'bomb-wall'), required=True)
args = ap.parse_args()
exe, out = args.exe.resolve(), args.out.resolve()
out.mkdir(parents=True, exist_ok=False)
shutil.copytree(exe.parent/'mods/packages', out/'mods/packages')
(out/'config.ini').write_text('[Audio]\nEnabled=1\nVolume=0\n[Video]\nFullscreen=0\n')
with socket.socket() as reserve:
    reserve.bind(('127.0.0.1', 0)); port = reserve.getsockname()[1]
env = {k: v for k, v in os.environ.items() if not k.startswith(('NES_NET_', 'NES_RB_', 'RNET_SIM_', 'RNET_RB_'))}
env.update(NESRECOMP_NO_LAUNCHER='1', SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy', NESRECOMP_REPLAY_DIR=str(out/'diagnostics'))
log = (out/'run.log').open('w')
p = subprocess.Popen([str(exe), str(args.rom.resolve()), '--coop-players', '4', '--coop-view', 'split', '--hidden', '--no-save', '--config', str(out/'config.ini'),
    '--mods-root', str(out/'mods'), '--tcp', str(port), '--exit-after', '24000'], cwd=out, env=env, stdout=log,
    stderr=subprocess.STDOUT, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
print('test-owned encounter PID', p.pid, flush=True)
while True:
    if p.poll() is not None: raise RuntimeError((out/'run.log').read_text())
    try: s = socket.create_connection(('127.0.0.1', port), timeout=.5); break
    except (ConnectionRefusedError, socket.timeout): time.sleep(.01)
s.settimeout(None); stream = s.makefile('rwb', buffering=0); seq = 0; observed = {}
def cmd(command, **kw):
    global seq
    seq += 1; stream.write((json.dumps(dict(id=seq, cmd=command, **kw))+'\n').encode())
    raw = stream.readline()
    if not raw: raise RuntimeError('Owned game closed TCP')
    r = json.loads(raw); assert r.get('ok'), r
    return r
def close():
    (out/'observed.json').write_text(json.dumps(observed, indent=2))
    if p.poll() is None:
        try: cmd('quit')
        except (OSError, RuntimeError, ValueError, AssertionError) as e:
            print('Owned game quit failed', p.pid, e, flush=True); return
    p.wait(); log.close()
atexit.register(close)
def frame(): return cmd('state')['frame']
def advance(n):
    target = frame()+n
    while frame() < target: time.sleep(.001)
def world():
    w = cmd('smb2_coop_world'); assert not w['failures'], w
    return w
def objects(room): return cmd('smb2_coop_objects', room=room)['objects']
def save(name): cmd('save_state', path=str(out/(name+'.cycstate')))
def pause(value=True): cmd('menu', **{'open': value})
def actor(player, **kw): return cmd('smb2_coop_actor', player=player, **kw)
def room_bytes(room, addr, length): return bytes.fromhex(cmd('smb2_coop_room', room=room, addr=addr, len=length)['hex'])
def room_byte(room, addr): return room_bytes(room, addr, 1)[0]
def hold(player, name, frames=8): cmd('action', player=player, name=name, frames=frames)
def wait_for(predicate, frames, label):
    end = frame()+frames
    while True:
        value = predicate()
        if value: return value
        if frame() >= end:
            w = world(); observed['failed_gate'] = {'label': label, 'world': w, 'objects': {a['room']: objects(a['room']) for a in w['actors']}}
            save('failed-gate'); raise AssertionError(('Finite guest-frame scenario exhausted', label, w))
        time.sleep(.001)
def start(stage):
    advance(180); hold(1, 'start', 4); advance(120)
    for addr, val in ((0x4e7, stage), (0x531, stage), (0x635, stage//3)): cmd('write_ram', addr=addr, val=val)
    for player in range(1, 5): hold(player, 'a', 4); advance(80)
    wait_for(lambda: world()['ready'], 1800, 'native stage entry'); pause()
    for player in range(1, 5): actor(player, invulnerability=255, health=31)
def continuation(checkpoint):
    with (out/'continuation.log').open('w') as f:
        result = subprocess.run([os.sys.executable, str(ROOT/'tests/smb2_coop_probe.py'), '--exe', str(exe), '--rom', str(args.rom.resolve()),
            '--out', str(out/'continuation'), '--coop-view', 'split', '--continue-from', str(out/(checkpoint+'.cycstate')), '--frames-after', '120', '--audio'],
            cwd=ROOT, env=env, stdout=f, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    assert result.returncode == 0, (out/'continuation.log').read_text()
def finished(scope):
    (out/'passed.json').write_text(json.dumps({'passed': True, 'case': args.case,
        'binary_sha256': hashlib.sha256(exe.read_bytes()).hexdigest(), 'scope': scope, 'forced': observed['forced']}, indent=2))
    print('PASS', scope, flush=True)

def generators():
    start(19)
    observed['forced'] = {'stage_room_positions_health_protection': True, 'spawn_timer_child_type_or_parent_update_result': False}
    for player, x in ((2, 432), (3, 912)):
        actor(player, area=1, x=x, y=96, state=0, invulnerability=255)
    room = world()['actors'][1]['room']
    pause(False)
    found = wait_for(lambda: [o for o in objects(room) if o['state']==1 and o['type'] in (0x15, 0x16)] if
        {o['type'] for o in objects(room) if o['state']==1 and o['type'] in (0x15, 0x16)}=={0x15, 0x16} else None,
        180, 'both authored generator parents activate')
    pause(); observed['parents_created'] = found
    assert len(found)==2 and len({o['source'] for o in found})==2 and all(o['source']!=255 for o in found), found
    actor(4, area=1, x=400, y=96, state=0, invulnerability=255)
    before = {'world': world(), 'objects': objects(room)}; observed['overlap_before'] = before
    save('generators-pending'); pause(False); advance(72); pause()
    after = {'world': world(), 'objects': objects(room)}; observed['overlap_after'] = after
    steps = after['world']['steps']-before['world']['steps']
    for parent in found:
        old = next(o for o in before['objects'] if o['slot']==parent['slot'])
        current = next(o for o in after['objects'] if o['slot']==parent['slot'])
        assert all(current[k]==old[k] for k in ('slot', 'source', 'type', 'state')), (old, current)
        assert current['updates']-old['updates']==steps, ('Generator updated more than once per shared world step', old, current, steps)
    children = [o for o in after['objects'] if o['state']==1 and o['source']==255 and o['type'] in (1, 9)]
    assert {o['type'] for o in children}=={1, 9}, children
    assert any(o['type']==1 and abs(o['x']-496)<160 for o in children), children
    assert any(o['type']==9 and abs(o['x']-976)<160 for o in children), children
    observed['native_children'] = children
    # No actor occupies this room: the original generated children and parent
    # animation state must be cached, with no hidden extra generator ticks.
    for player in (2, 3, 4): actor(player, area=0, x=80+player*32, y=96, state=0, invulnerability=255)
    inactive = objects(room); observed['inactive_before'] = inactive
    pause(False); advance(72); pause()
    cached = objects(room); observed['inactive_after'] = cached
    assert cached==inactive, ('Unoccupied jar-generator room continued simulating', inactive, cached)
    actor(2, area=1, x=432, y=96, state=0, invulnerability=255)
    actor(3, area=1, x=912, y=96, state=0, invulnerability=255)
    returned = objects(room); observed['returned'] = returned
    assert returned==cached, ('Revisit replaced native parents/children', cached, returned)
    save('generators-cached-return'); continuation('generators-pending')
    finished('both native jar-generator child branches, one parent tick per shared step under three overlapping actors, inactive cache/revisit, full native/interpreter audio continuation')

def bomb_wall():
    start(0)
    observed['forced'] = {'stage_room_positions_health_protection': True, 'bomb_creation_fuse_explosion_or_terrain_result': False}
    table = (ROOT/'disasm/smb2/src/levels/level-data-pointers.asm').read_text().split('LevelDataPointersHi:')[0]
    group = re.search(r'; Level 1-1\s*\n(.*?)(?=\s*; Level|\Z)', table, re.S)[1]
    observed['maps'] = {}; choice = None
    solid_top = lambda t: t >= (0x12, 0x60, 0x91, 0xca)[t>>6]
    solid_body = lambda t: t >= (0x18, 0x69, 0x98, 0xd5)[t>>6]
    for area, label in enumerate(re.findall(r'\.db <(LevelData_\w+)', group)):
        if label != f'LevelData_1_1_Area{area}': continue
        actor(2, area=area, x=120, y=80, state=0, invulnerability=255)
        room = world()['actors'][1]['room']; pages = room_byte(room, SYMBOLS['CurrentLevelPages'])+1
        horizontal = room_byte(room, SYMBOLS['IsHorizontalLevel'])
        terrain = room_bytes(room, 0x6000, pages*240)
        def xy(i): return ((i//240*256 if horizontal else 0)+i%16*16, (0 if horizontal else i//240*240)+i%240//16*16)
        grass = [dict(offset=i, x=xy(i)[0], y=xy(i)[1]) for i, t in enumerate(terrain) if t==0x48]
        walls = [dict(offset=i, x=xy(i)[0], y=xy(i)[1]) for i, t in enumerate(terrain) if t==0x9d]
        observed['maps'][area] = dict(room=room, pages=pages, horizontal=horizontal, grass=grass, walls=walls)
        if grass and walls:
            safe = [w for w in walls if w['offset']%16>1 and w['offset']+32<len(terrain) and
                w['y']>=32 and terrain[w['offset']+16]==0x9d and
                not solid_body(terrain[w['offset']-1]) and not solid_body(terrain[w['offset']+15]) and solid_top(terrain[w['offset']+31])]
            choice = dict(area=area, room=room, horizontal=horizontal, terrain=terrain.hex(), grass=grass[0], wall=(safe or walls)[0], safe=bool(safe)); break
    observed['authored'] = choice
    assert choice, 'No authored 1-1 room containing both bomb grass and bombable bricks'
    assert choice['safe'], 'An authored safe bomb/brick setup is needed; do not invent collision geometry'
    room = choice['room']; grass = choice['grass']; wall = choice['wall']
    actor(2, x=grass['x'], y=grass['y']-16, state=0, invulnerability=255)
    actor(3, area=choice['area'], x=wall['x']-48, y=wall['y'], state=0, invulnerability=255)
    save('bomb-pickup-pending'); pause(False); advance(8); hold(2, 'b', 8)
    bomb = wait_for(lambda: next((o for o in objects(room) if o['type']==0x37 and o['state']==1), None), 180, 'original bomb grass pickup')
    wait_for(lambda: world()['actors'][1]['holding'] and world()['actors'][1]['state']==0, 180, 'original bomb lifting completes'); pause()
    observed['pulled'] = {'world': world(), 'bomb': bomb}
    assert room_byte(room, 0x6000+grass['offset']) != 0x48
    pause(False); advance(4); hold(3, 'right', 96)
    def blocked_now():
        w = world()
        return w if w['actors'][2]['collision']&1 else None
    blocked = wait_for(blocked_now, 100, 'Original wall blocks native horizontal motion'); pause()
    observed['native_collision_blocked'] = blocked
    assert blocked['actors'][2]['collision']&1 and blocked['actors'][2]['x']<wall['x'], blocked
    hold(3, 'right', 1)
    # Throw the native bomb, then place its late fuse next to the authored wall.
    # Native creation, release, fuse, explosion and map edits remain untouched;
    # this intentionally does not qualify an ordinary throw trajectory.
    # Release from the open grass platform. The original native throw guard
    # correctly refuses to put a carried bomb directly into a solid wall.
    save('bomb-fuse'); pause(False); advance(4); hold(2, 'b', 8)
    wait_for(lambda: not world()['actors'][1]['holding'], 180, 'original bomb throw releases ownership')
    last_protected = world()['steps']
    late_saved = False
    def wall_destroyed():
        nonlocal last_protected, late_saved
        w = world()
        if w['steps']-last_protected >= 128:
            for player in range(1, 5): actor(player, invulnerability=255)
            last_protected = w['steps']
        active = next((o for o in objects(room) if o['slot']==bomb['slot'] and o['type']==0x37), None)
        if not late_saved and active and active['state']==1 and active['timer']<=90:
            pause(); cmd('smb2_coop_object', room=room, slot=bomb['slot'], x=wall['x']-16, y=wall['y']+16)
            observed['positioned_late_bomb'] = next(o for o in objects(room) if o['slot']==bomb['slot'])
            save('bomb-late-fuse'); pause(False); late_saved=True
        return w if room_byte(room, 0x6000+wall['offset']) != 0x9d else None
    result = wait_for(wall_destroyed, 420, 'native bomb explosion clears authored brick'); pause()
    observed['destroyed'] = {'world': result, 'objects': objects(room), 'tiles': room_bytes(room, 0x6000, len(bytes.fromhex(choice['terrain']))).hex()}
    assert all(not a['fallen'] for a in result['actors']) and not result['progressing'], result
    cleared = room_bytes(room, 0x6000, len(bytes.fromhex(choice['terrain'])))
    assert cleared[wall['offset']] == 0x40, ('Expected original sky tile', cleared[wall['offset']])
    pause(False); advance(4); hold(3, 'right', 32)
    crossed = wait_for(lambda: world() if world()['actors'][2]['x']>=wall['x'] else None, 48, 'Native collision follows bomb-cleared brick')
    pause(); observed['native_collision_crossed'] = crossed
    cleared = room_bytes(room, 0x6000, len(cleared))
    for player in (2, 3): actor(player, area=0, x=80+player*32, y=96, state=0, invulnerability=255)
    pause(False); advance(40); pause()
    assert room_bytes(room, 0x6000, len(cleared))==cleared
    actor(2, area=choice['area'], x=wall['x']-32, y=wall['y'], state=0, invulnerability=255)
    assert room_bytes(room, 0x6000, len(cleared))==cleared
    save('bomb-wall-cached-return'); assert late_saved; continuation('bomb-late-fuse')
    finished('native bomb-grass pickup/fuse/explosion destroys original brick terrain and changes another player collision, cached edits survive inactive revisit, full native/interpreter explosion/audio continuation')

if args.case=='generators': generators()
else: bomb_wall()
close(); atexit.unregister(close)
