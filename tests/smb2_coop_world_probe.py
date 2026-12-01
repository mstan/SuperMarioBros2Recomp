from pathlib import Path
import json
import os
import socket
import subprocess
import argparse
import time
import struct
import atexit
import shutil
from smb2_coop_probe import mod_record

root=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description='Finite native co-op actor and original-door room regression through the game TCP interface.')
parser.add_argument('--exe',type=Path,required=True)
parser.add_argument('--rom',type=Path,required=True)
parser.add_argument('--out',type=Path,required=True)
parser.add_argument('--rooms',action='store_true')
parser.add_argument('--audio',action='store_true',help='With --rooms: native BGM by room, secondary-room jump FX, overlap deduplication and fallen-seat music retention')
parser.add_argument('--four-rooms',action='store_true',help='Keep four distinct authored areas live and qualify their shared simulation and independent pictures')
parser.add_argument('--pickup',action='store_true',help='Pull original grass in P2 room before P1 arrives; implies --rooms')
parser.add_argument('--transfer',action='store_true',help='Carry one native grass object through three doors into cached and new rooms')
parser.add_argument('--doors',action='store_true',help='Overlap two native door animations without erasing or borrowing another entrant')
parser.add_argument('--progress',type=int,choices=(1,2,3,4),help='Force boss/prerequisite setup, then use native hawkmouth, bonus and next-stage handlers')
parser.add_argument('--finale',type=int,choices=(2,3,4),help='Force Wart health to zero in 7-2, then use the native death, final door and ending sequence from this seat')
parser.add_argument('--warp',type=int,choices=(1,2,3,4),help='Force native warp-jar entry and verify the original team warp flow')
parser.add_argument('--race',action='store_true',help='Complete a native warp and hawkmouth on the same step; use --progress 2 or 4')
parser.add_argument('--deaths',action='store_true',help='Force native dying states and check individual waiting and one-life team retry')
parser.add_argument('--game-over',choices=('continue','new'),help='Force a one-life wipe and use the native continue or new-campaign flow')
parser.add_argument('--first-fallen',type=int,choices=(1,2,3,4),default=2)
parser.add_argument('--interp-only',action='store_true')
parser.add_argument('--paced',action='store_true',help='Use normal frame pacing when host polling could skip short scripted input windows')
parser.add_argument('--widescreen',choices=('fit','16:9','21:9','32:9'))
parser.add_argument('--pool',action='store_true',help='Use native doors to bring four players to one room, then test distant activation and overlap')
parser.add_argument('--contacts',action='store_true',help='Place all four beside one native enemy, retaining hostile damage and one AI update per step; use --pool')
parser.add_argument('--contact-nearest',type=int,choices=(1,2,3,4),default=1,help='Closest seat for the AI binding in the native contact fixture')
parser.add_argument('--friendly-bomb',action='store_true',help='After hostile-contact control, pull/throw a native bomb and overlap its explosion without invulnerability; use --contacts')
parser.add_argument('--held-bomb',action='store_true',help='Let the friendly bomb expire while still held; use --friendly-bomb')
parser.add_argument('--heart',type=int,choices=(1,2,3,4),help='After actual hostile damage, force the eighth defeat and verify only this native heart collector heals; use --contacts')
parser.add_argument('--subspace',nargs='?',type=int,const=2,choices=(1,2,3,4),help='Seat using an authored potion, native door, mushroom and timed return')
parser.add_argument('--subspace-peer',choices=('separate','overlap'),help='P3 visits another window or the same cached Subspace; use --subspace 2')
parser.add_argument('--subspace-retry',action='store_true',help='After native mushroom collection, force a team wipe, preserve stage upgrades, then check their native reset on warp advancement')
parser.add_argument('--jar',type=int,choices=(1,2,3,4),help='Enter an authored pointer jar and use the native above-top return')
parser.add_argument('--jar-generic',action='store_true',help='Use the authored one-screen regular jar instead of a pointer jar')
parser.add_argument('--jar-peer',action='store_true',help='A second player shares the jar, returns later, then checks cached re-entry; use --jar 1 or 2')
parser.add_argument('--key',action='store_true',help='Use native B pickup of the authored jar key and verify its unique cross-room Phanto; use --jar 2 --jar-peer')
parser.add_argument('--teammates',type=int,choices=(1,2,3,4),help='Stand on, lift, carry and throw another real character using native B input')
parser.add_argument('--teammate-door',action='store_true',help='Carry the teammate through an original door before throwing; use --teammates')
parser.add_argument('--teammate-death',choices=('carrier','passenger'),help='Force one native dying state while carrying, then check release and individual waiting')
parser.add_argument('--teammate-size',action='store_true',help='Force health adjustments while held; require native shrink/grow and preserve an in-progress change when thrown')
parser.add_argument('--carried-subspace',action='store_true',help='Carry P3 into Subspace, release, and verify both native timed returns; use --subspace 2')
args=parser.parse_args()
assert not args.audio or args.rooms,'Use --audio with --rooms'
jar_prefix='' if args.jar==1 else f'{args.jar}:'
jar_peer=2 if args.jar==1 else 3
subspace_delay=240 if args.subspace==1 else 0
subspace_prefix='' if args.subspace==1 else f'{args.subspace}:'
subspace_fallen=3 if args.subspace==4 else 4
deaths_mode=args.deaths or bool(args.game_over)
progress_delay=400 if args.progress==1 else 0
wrong_prefix='2:' if args.progress==1 else ''
finisher_prefix='' if args.progress==1 else f'{args.progress}:'
pickup_mode=args.pickup or args.transfer
rooms_mode=args.rooms or pickup_mode or args.pool or args.doors
assert not (rooms_mode and deaths_mode),'Use separate room and death scenarios'
assert not(args.four_rooms and (rooms_mode or deaths_mode or args.progress or args.finale or args.warp or args.subspace or args.jar or args.teammates)),'Use a separate four-room scenario'
assert not (args.pool and pickup_mode),'Use separate pickup and pool scenarios'
assert not(args.doors and (args.pool or pickup_mode)),'Use separate door, pickup and pool scenarios'
assert not(args.progress and (rooms_mode or deaths_mode)),'Use a separate campaign scenario'
assert not(args.finale and (args.progress or rooms_mode or deaths_mode or args.warp or args.subspace or args.jar or args.teammates)),'Use a separate finale scenario'
assert not(args.warp and (args.progress or rooms_mode or deaths_mode)),'Use a separate warp scenario'
assert not(args.race and args.progress not in (2,4)),'The race uses --progress 2 or 4'
assert not(args.subspace_peer and args.subspace!=2),'The Subspace peer case uses --subspace 2'
assert not(args.subspace_retry and (not args.subspace or args.carried_subspace)),'The upgrade retry case requires native mushroom collection'
assert not(args.jar_peer and args.jar not in (1,2)),'The jar peer case uses --jar 1 or 2'
assert not(args.key and (args.jar!=2 or not args.jar_peer or args.jar_generic)),'The key case uses --jar 2 --jar-peer'
assert not(args.teammate_door and not args.teammates),'The carried-door case uses --teammates'
assert not(args.teammate_death and (not args.teammates or args.teammate_door)),'The carried death case uses --teammates without a door'
assert not(args.teammate_size and (not args.teammates or args.teammate_door or args.teammate_death)),'The carried size case uses --teammates alone'
assert not(args.carried_subspace and (args.subspace!=2 or args.subspace_peer)),'The carried Subspace case uses --subspace 2 alone'
assert not(args.contacts and not args.pool),'The native contact case uses --pool'
assert not(args.friendly_bomb and not args.contacts),'The friendly bomb case uses --contacts'
assert not(args.held_bomb and not args.friendly_bomb),'The held bomb case uses --friendly-bomb'
assert not(args.heart and (not args.contacts or args.friendly_bomb)),'The heart case uses --contacts without a bomb'
out=args.out.resolve()
out.mkdir(parents=True,exist_ok=False)
exe=args.exe.resolve()
rom=args.rom.resolve()
mods=out/'mods'
shutil.copytree(exe.parent/'mods'/'packages',mods/'packages')
timeline=out/'movement.input'
timeline.write_text('0 -\n180 START\n182 -\n300 A\n302 -\n380 2:A\n382 2:-\n460 3:A\n462 3:-\n540 4:A\n542 4:-\n'+
    '1190 2:-\n1190 3:-\n1190 4:-\n'
    '1350 2:RIGHT\n1358 2:-\n1370 3:A\n1378 3:-\n'+
    ('1460 2:UP\n1468 2:-\n'+('1570 2:B\n1578 2:-\n1740 UP\n1748 -\n' if pickup_mode else '1600 UP\n1608 -\n') if rooms_mode else '')+
    ('1740 2:UP\n1748 2:-\n1960 2:UP\n1968 2:-\n2360 2:UP\n2368 2:-\n' if args.transfer else '')+
    ('1970 UP\n1972 -\n1978 2:UP\n1980 2:-\n' if args.doors else '')+
    ('1420 UP\n1428 -\n1600 UP\n1608 -\n1700 UP\n1708 -\n' if args.progress==1 else '')+
    ('2100 START\n2102 -\n' if args.game_over=='continue' else
     '2090 SELECT\n2092 -\n2100 START\n2102 -\n2300 START\n2302 -\n2680 RIGHT\n2682 -\n2700 A\n2702 -\n2780 2:A\n2782 2:-\n2860 3:A\n2862 3:-\n2940 4:A\n2942 4:-\n' if args.game_over=='new' else '')+
    (''.join(f'{f+progress_delay} {wrong_prefix}A\n{f+progress_delay+2} {wrong_prefix}-\n' for f in (1990,2020,2050))+
     ''.join(f'{f+progress_delay} {finisher_prefix}A\n{f+progress_delay+2} {finisher_prefix}-\n' for f in (2160,2200,2240)) if args.progress else '')+
    ('1650 2:RIGHT\n1660 2:-\n1800 3:UP\n1808 3:-\n2000 4:UP\n2008 4:-\n' if args.pool else ''))
if args.subspace:
    with timeline.open('a') as f:
        if args.subspace==1:f.write('1420 UP\n1428 -\n')
        for frame,button in ((1470,'B'),(1570,'B'),(1940 if args.carried_subspace else 1840,'UP')):
            f.write(f'{frame+subspace_delay} {subspace_prefix}{button}\n{frame+subspace_delay+8} {subspace_prefix}-\n')
        if not args.carried_subspace:f.write(f'{1960+subspace_delay} {subspace_prefix}B\n{1968+subspace_delay} {subspace_prefix}-\n')
        if args.carried_subspace:f.write('1840 2:B\n1848 2:-\n2090 2:B\n2098 2:-\n')
        if args.subspace_peer:
            for frame,button in ((1520,'B'),(1620 if args.subspace_peer=='separate' else 1790,'B'),(1890 if args.subspace_peer=='separate' else 2060,'UP')):
                f.write(f'{frame} 3:{button}\n{frame+8} 3:-\n')
            if args.subspace_peer=='separate':f.write('2170 3:B\n2178 3:-\n')
if args.jar:
    with timeline.open('a') as f:
        f.write(f'1470 {jar_prefix}DOWN\n1480 {jar_prefix}-\n')
        if args.jar_peer:f.write(f'1530 {jar_peer}:DOWN\n1540 {jar_peer}:-\n1930 {jar_prefix}DOWN\n1940 {jar_prefix}-\n')
        if args.key:f.write('1570 2:B\n1578 2:-\n1870 2:B\n1878 2:-\n1950 3:B\n1958 3:-\n2070 3:UP\n2078 3:-\n2230 UP\n2238 -\n')
if args.teammates:
    prefix='' if args.teammates==1 else f'{args.teammates}:'
    with timeline.open('a') as f:
        f.write(f'1510 {prefix}B\n1518 {prefix}-\n1590 {prefix}RIGHT\n1620 {prefix}-\n')
        if args.teammate_size:
            held_prefix='2:' if args.teammates==1 else ''
            f.write(f'1600 {held_prefix}RIGHT\n1610 {held_prefix}-\n')
        if not args.teammate_death:
            f.write(f'1670 {prefix}UP\n1678 {prefix}-\n1820 {prefix}RIGHT\n1840 {prefix}-\n1870 {prefix}B\n1878 {prefix}-\n' if args.teammate_door else f'1670 {prefix}B\n1678 {prefix}-\n')
if args.friendly_bomb:
    with timeline.open('a') as f:f.write('2370 B\n2378 -\n'+('' if args.held_bomb else '2470 B\n2478 -\n'))
if args.finale:
    with timeline.open('a') as f:f.write(f'1960 {args.finale}:UP\n1968 {args.finale}:-\n')
if args.four_rooms:
    with timeline.open('a') as f:f.write('1450 RIGHT\n1468 -\n1450 2:LEFT\n1468 2:-\n1450 3:A\n1468 3:-\n1450 4:RIGHT\n1468 4:-\n')
timeline.write_text(''.join(sorted(timeline.read_text().splitlines(keepends=True),key=lambda line:int(line.split()[0]))))
if args.audio:
    lines=timeline.read_text().splitlines(keepends=True)+['1550 2:A\n','1554 2:-\n']
    timeline.write_text(''.join(sorted(lines,key=lambda line:int(line.split()[0]))))
(out/'config.ini').write_text('[Audio]\nEnabled=1\nVolume=0\n[Video]\nFullscreen=0\n')
with socket.socket() as reserve:
    reserve.bind(('127.0.0.1',0))
    port=reserve.getsockname()[1]
log=(out/'run.log').open('w')
p=subprocess.Popen([str(exe),str(rom),'--coop-players','4','--coop-view','split','--hidden','--no-save','--mods-root',str(mods),
    '--config',str(out/'config.ini'),'--window-input',str(timeline),'--exit-after','2200' if args.audio else '14000' if args.finale else '1800' if args.four_rooms else '5000' if args.subspace_retry else '3100' if args.friendly_bomb else '2100' if args.teammate_door else '1900' if args.teammates else '2400' if args.jar else '2800' if args.subspace else '4100' if args.game_over=='new' else '3300' if args.game_over else str(3600+progress_delay) if args.progress else '3000' if args.warp else '2800' if args.transfer else '2600' if args.pool else '2400' if deaths_mode or args.doors else '2200' if pickup_mode else '1900' if rooms_mode else '1500',
    '--tcp',str(port)]+([] if args.paced else ['--uncapped'])+(['--interp-only'] if args.interp_only else [])+
    (['--widescreen',args.widescreen] if args.widescreen else []),cwd=out,stdout=log,stderr=subprocess.STDOUT,
    creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0,
    env={**os.environ,'NESRECOMP_NO_LAUNCHER':'1','SDL_AUDIODRIVER':'dummy',
         'SDL_VIDEODRIVER':'dummy','NESRECOMP_REPLAY_DIR':str(out/'diagnostics')})
print('test-owned PID',p.pid,flush=True)
while True:
    if p.poll() is not None: raise RuntimeError((out/'run.log').read_text())
    try:
        sock=socket.create_connection(('127.0.0.1',port),timeout=5)
        break
    except ConnectionRefusedError: time.sleep(.02)
sock.settimeout(None)  # Observation waits cannot terminate a healthy finite workload.
stream=sock.makefile('rwb',buffering=0)
seq=0

def door_offsets(terrain):
    # Dark doorways have two identical tiles; enter through the lower one.
    return [i for i,t in enumerate(terrain) if t in (0x50,0x51,0x52,0x83) and
            not(t==0x83 and i+16<len(terrain) and terrain[i+16]==0x83)]

def door_to(terrain,pointers,area):
    return next(i for i in door_offsets(terrain) if pointers[2*(i//240)]==0 and pointers[2*(i//240)+1]>>4==area)
def request(cmd,**kw):
    global seq
    seq+=1
    stream.write((json.dumps(dict(id=seq,cmd=cmd,**kw))+'\n').encode())
    reply=json.loads(stream.readline())
    assert reply.get('ok'),reply
    return reply

def jar_exit_checkpoint(player,name):
    request('menu',**{'open':True})
    request('smb2_coop_actor',player=player,y=-32,state=0)
    pending=request('smb2_coop_world')
    request('save_state',path=str(out/name))
    request('load_state',path=str(out/name))
    restored=request('smb2_coop_world')
    assert {k:v for k,v in pending.items() if k!='id'}=={k:v for k,v in restored.items() if k!='id'}
    request('menu',**{'open':False})

observed={}
def preserve_and_close():
    (out/'observed.json').write_text(json.dumps(observed,indent=2))
    if p.poll() is None:
        try:request('quit')
        except (OSError,AssertionError,ValueError) as error:
            print('Test-owned game still live; quit request failed:',p.pid,error,flush=True)
            return
        p.wait()
atexit.register(preserve_and_close)
last_protected=0
while p.poll() is None:
    state=request('state')
    frame=state['frame']
    if args.finale and frame>=700 and 'final_stage' not in observed:
        observed['final_stage']=request('smb2_coop_world')
        assert not observed['final_stage']['started']
        request('write_ram',addr=0x4e7,val=19)
        request('write_ram',addr=0x531,val=19)
        request('write_ram',addr=0x635,val=6)
    if args.key and frame>=1650:
        assert request('read_ram',addr=0x4fb,len=2)['hex']=='0000','Key/Phanto processing must not alter mushroom-consumption flags'
    if args.teammates or args.carried_subspace:
        linked=request('smb2_coop_world')
        assert linked['failures']==0,linked
        for link in linked['links']:
            if link['held_by']:
                assert linked['actors'][link['seat']-1]['room']==linked['actors'][link['held_by']-1]['room'],linked
    if args.jar and frame>=700 and 'jar_stage' not in observed:
        observed['jar_stage']=request('smb2_coop_world')
        assert not observed['jar_stage']['started']
        request('write_ram',addr=0x4e7,val=1)
        request('write_ram',addr=0x531,val=1)
    if (args.progress or args.warp or args.game_over) and frame>=700 and 'coin_setup' not in observed:
        observed['coin_setup']=request('smb2_coop_world')
        assert not observed['coin_setup']['started'],'Set team coin fixture before gameplay initialization'
        request('write_ram',addr=0x62b,val=1)
        if args.game_over:request('write_ram',addr=0x4ed,val=1)
    # These are movement/room/pool checks, not ordinary combat qualification.
    # Activation now includes enemies that the old single camera never loaded.
    if frame>=900 and frame-last_protected>=80 and not(args.teammates and frame>=1640) and not(args.contacts and frame>=2100):
        if request('smb2_coop_world')['ready']:
            for seat in range(1,5):request('smb2_coop_actor',player=seat,invulnerability=255)
        last_protected=frame
    if frame>=1300 and 'before' not in observed:
        observed['before']=request('smb2_coop_world')
        if args.subspace==1:
            terrain=bytes.fromhex(request('read_ram',addr=0x6000,len=2400)['hex'])
            door=door_offsets(terrain)[-1]
            request('smb2_coop_actor',player=1,x=(door%16)*16,y=(door//240)*240+((door%240)//16)*16-16,invulnerability=255)
            observed['p1_door_setup_frame']=request('state')['frame']
            assert observed['p1_door_setup_frame']<1420,'Door setup must precede its scheduled native Up input'
            request('save_state',path=str(out/'intro-door-pending.cycstate'))
            observed['before']=request('smb2_coop_world')
        if args.audio:
            a=request('smb2_coop_audio');observed['audio_overlap']=a
            assert a['active'] and not a['failures'] and a['rooms']==1,a
        if args.pool:
            observed['physics_check']=request('smb2_coop_physics_check')
            assert observed['physics_check']['failures']==0,observed['physics_check']
    if frame>=1360 and 'move' not in observed:
        observed['move']=request('smb2_coop_world')
    if frame>=1390 and 'jump' not in observed:
        observed['jump']=request('smb2_coop_world')
        request('screenshot',layer='picture',path=str(out/'split.png'))
        assert struct.unpack('>II',(out/'split.png').read_bytes()[16:24])==(640,480)
        if args.widescreen:observed['widescreen']=request('smb2_ws_state')
        request('save_state',path=str(out/'world.cycstate'))
        if args.progress==1:
            terrain=bytes.fromhex(request('read_ram',addr=0x6000,len=2400)['hex'])
            door=door_offsets(terrain)[-1]
            request('smb2_coop_actor',player=1,x=(door%16)*16,y=(door//240)*240+((door%240)//16)*16-16,invulnerability=255)
        if args.warp:
            warp_fallen=2 if args.warp!=2 else 3
            prior=observed['jump']['actors'][warp_fallen-1]
            request('smb2_coop_actor',player=warp_fallen,y=prior['y']+512,state=7)
        if not rooms_mode and not deaths_mode and not args.progress and not args.warp and not args.subspace and not args.jar and not args.teammates and not args.finale and not args.four_rooms: break
        if deaths_mode:
            observed['lives_before']=int(request('read_ram',addr=0x4ed,len=1)['hex'],16)
            request('smb2_coop_actor',player=args.first_fallen,y=observed['jump']['actors'][args.first_fallen-1]['y']+512,state=7)
        elif rooms_mode:
            terrain=bytes.fromhex(request('read_ram',addr=0x6000,len=2400)['hex'])
            doors=door_offsets(terrain)
            assert doors, 'No original door in intro room'
            observed['doors']=doors
            offset=doors[-1]
            dx=(offset%16)*16;dy=(offset//240)*240+((offset%240)//16)*16-16
            observed['door_position']=[dx,dy]
            request('smb2_coop_actor',player=2,x=dx,y=dy,invulnerability=255)
    if args.four_rooms:
        if frame>=1420 and 'four_room_setup' not in observed:
            for seat in range(2,5):request('smb2_coop_actor',player=seat,area=seat-1,x=120,y=80)
            observed['four_room_setup']=request('smb2_coop_world')
            assert len({a['room'] for a in observed['four_room_setup']['actors']})==4,observed['four_room_setup']
            observed['four_room_objects_before']=[request('smb2_coop_objects',room=a['room']) for a in observed['four_room_setup']['actors']]
            request('save_state',path=str(out/'four-rooms-pending.cycstate'))
        if frame>=1600 and 'four_room_result' not in observed:
            w=request('smb2_coop_world');observed['four_room_result']=w
            assert not w['failures'] and len({a['room'] for a in w['actors']})==4,w
            assert [a['area'] for a in w['actors']]==[0,1,2,3],w
            later=[request('smb2_coop_objects',room=a['room']) for a in w['actors']]
            observed['four_room_objects_after']=later
            steps=w['steps']-observed['four_room_setup']['steps']
            for before,after in zip(observed['four_room_objects_before'],later):
                old={o['slot']:o for o in before['objects']}
                authored=[o['source'] for o in after['objects'] if o['source']<128]
                assert len(authored)==len(set(authored)),after
                for o in after['objects']:
                    if o['slot'] in old and o['source']==old[o['slot']]['source']:
                        assert 0<=o['updates']-old[o['slot']]['updates']<=steps+1,(old[o['slot']],o,steps)
            request('screenshot',layer='picture',path=str(out/'four-rooms.png'))
            request('save_state',path=str(out/'four-rooms-running.cycstate'))
            break
    if args.finale:
        if frame>=1420 and 'wart_room' not in observed:
            request('smb2_coop_actor',player=args.finale,area=5,x=640,y=128,invulnerability=255)
            dead=4 if args.finale==2 else 2
            request('smb2_coop_actor',player=dead,y=900,state=7)
            observed['wart_room']=request('smb2_coop_world')
            boss_room=observed['wart_room']['actors'][args.finale-1]['room']
        if frame>=1450 and 'wart_damage' not in observed:
            objects=request('smb2_coop_objects',room=boss_room)['objects']
            observed['wart_damage']=objects
            wart=next(o for o in objects if o['type']==0x2c and o['state']==1)
            request('smb2_coop_object',room=boss_room,slot=wart['slot'],health=0)
            request('save_state',path=str(out/'wart-defeat-pending.cycstate'))
        if frame>=1900 and 'final_door' not in observed:
            terrain=bytes.fromhex(request('smb2_coop_room',room=boss_room,addr=0x6000,len=2400)['hex'])
            observed['final_door']={'objects':request('smb2_coop_objects',room=boss_room),'tiles':[i for i,t in enumerate(terrain) if t==0x56]}
            door=observed['final_door']['tiles'][0]
            request('smb2_coop_actor',player=args.finale,x=(door//240)*256+(door%16)*16,y=((door%240)//16)*16-16)
            request('save_state',path=str(out/'final-door-pending.cycstate'))
        if frame>=2100 and 'ending' not in observed:
            observed['ending']=request('smb2_coop_world')
            assert observed['ending']['progressing'] and observed['ending']['finisher']==args.finale,observed['ending']
            request('screenshot',layer='picture',path=str(out/'ending-subcons.png'))
        if frame>=2100:
            milestone=int(request('read_ram',addr=0x6f3,len=1)['hex'],16)
            if milestone>=2 and 'sleeping' not in observed:
                observed['sleeping']={'frame':frame,'milestone':milestone}
                request('screenshot',layer='picture',path=str(out/'ending-sleeping.png'))
        if frame>=13500:
            observed['ending_complete']=request('smb2_coop_world')
            assert 'sleeping' in observed and not observed['ending_complete']['failures'],observed
            observed['cast_sequence']=int(request('read_ram',addr=0x29,len=1)['hex'],16)
            assert observed['cast_sequence']==10,observed['cast_sequence']
            request('screenshot',layer='picture',path=str(out/'ending-final.png'))
            break
    if args.teammates:
        carrier=args.teammates;victim=2 if carrier==1 else 1
        if frame>=1420 and 'teammate_setup' not in observed:
            observed['teammate_setup']=request('smb2_coop_world')
            for seat in range(1,5):
                request('smb2_coop_actor',player=seat,x=144 if seat in (carrier,victim) else 32 if seat==3 else 224,
                        y=384 if seat==carrier else 448,state=0)
        if frame>=1490 and 'standing' not in observed:
            observed['standing']=request('smb2_coop_world')
            assert observed['standing']['links'][carrier-1]['standing_on']==victim,observed['standing']
            assert observed['standing']['actors'][carrier-1]['y']+32==observed['standing']['actors'][victim-1]['y']
        if frame>=1570 and 'carrying' not in observed:
            request('menu',**{'open':True})
            observed['carrying']=request('smb2_coop_world')
            assert observed['carrying']['links'][carrier-1]['carrying']==victim,observed['carrying']
            assert observed['carrying']['links'][victim-1]['held_by']==carrier,observed['carrying']
            assert observed['carrying']['actors'][carrier-1]['holding'],observed['carrying']
            request('screenshot',layer='picture',path=str(out/'teammate-carried.png'))
            request('save_state',path=str(out/'teammate-carried.cycstate'))
            request('load_state',path=str(out/'teammate-carried.cycstate'))
            restored=request('smb2_coop_world')
            assert {k:v for k,v in observed['carrying'].items() if k!='id'}=={k:v for k,v in restored.items() if k!='id'}
            if args.teammate_size:
                request('smb2_coop_actor',player=victim,health=15)
                request('save_state',path=str(out/'held-shrink-pending.cycstate'))
            request('menu',**{'open':False})
        if frame>=1640 and 'carried_movement' not in observed:
            observed['carried_movement']=request('smb2_coop_world')
            a=observed['carried_movement']['actors']
            assert a[carrier-1]['x']>observed['carrying']['actors'][carrier-1]['x'],observed['carried_movement']
            assert abs(a[carrier-1]['x']-a[victim-1]['x'])<=1,observed['carried_movement']
            if args.teammate_size:
                assert a[victim-1]['health']==15 and a[victim-1]['state']==0,observed['carried_movement']
                assert observed['carried_movement']['links'][victim-1]['size']==1,observed['carried_movement']
            for seat in range(1,5):request('smb2_coop_actor',player=seat,invulnerability=0)
            if args.teammate_death:
                dead=carrier if args.teammate_death=='carrier' else victim
                request('smb2_coop_actor',player=dead,y=a[dead-1]['y']+512,state=7)
            if args.teammate_door:
                terrain=bytes.fromhex(request('read_ram',addr=0x6000,len=2400)['hex'])
                door=door_offsets(terrain)[-1]
                request('smb2_coop_actor',player=carrier,x=(door%16)*16,y=(door//240)*240+((door%240)//16)*16-16)
        if args.teammate_size and frame>=1660 and 'held_healing' not in observed:
            request('menu',**{'open':True})
            request('smb2_coop_actor',player=victim,health=31)
            observed['held_healing']=request('smb2_coop_world')
            request('save_state',path=str(out/'held-grow-pending.cycstate'))
            request('menu',**{'open':False})
        if args.teammate_door and frame>=1800 and 'carried_door' not in observed:
            observed['carried_door']=request('smb2_coop_world')
            a=observed['carried_door']['actors']
            assert a[carrier-1]['room']!=observed['carrying']['actors'][carrier-1]['room'],observed['carried_door']
            assert a[carrier-1]['room']==a[victim-1]['room'],observed['carried_door']
            assert observed['carried_door']['links'][victim-1]['held_by']==carrier,observed['carried_door']
            assert all(a[s-1]['room']==observed['carrying']['actors'][s-1]['room'] for s in range(1,5) if s not in (carrier,victim))
            request('screenshot',layer='picture',path=str(out/'teammate-door.png'))
        if args.teammate_death and frame>=1840:
            observed['carried_death']=request('smb2_coop_world')
            w=observed['carried_death']
            assert w['actors'][dead-1]['fallen'],w
            assert sum(a['fallen'] for a in w['actors'])==1 and w['lives']==observed['carrying']['lives'],w
            assert not w['links'][carrier-1]['carrying'] and not w['links'][victim-1]['held_by'],w
            assert w['failures']==0,w
            break
        if not args.teammate_death and frame>=(1872 if args.teammate_door else 1672) and 'thrown' not in observed:
            observed['thrown']=request('smb2_coop_world')
            assert not observed['thrown']['links'][carrier-1]['carrying'] and not observed['thrown']['links'][victim-1]['held_by'],observed['thrown']
            assert observed['thrown']['links'][victim-1]['vx'] or observed['thrown']['links'][victim-1]['vy'],observed['thrown']
            assert observed['thrown']['actors'][victim-1]['x']!=observed['thrown']['actors'][carrier-1]['x'],observed['thrown']
            assert observed['thrown']['failures']==0,observed['thrown']
            assert [a['health'] for a in observed['thrown']['actors']]==[a['health'] for a in observed['teammate_setup']['actors']]
            request('screenshot',layer='picture',path=str(out/'teammate-thrown.png'))
            if args.teammate_size:
                assert observed['thrown']['actors'][victim-1]['state']==8 and observed['thrown']['links'][victim-1]['state_timer']>0,observed['thrown']
                continue
            break
        if args.teammate_size and frame>=1730 and 'size_finished' not in observed:
            observed['size_finished']=request('smb2_coop_world')
            a=observed['size_finished']['actors'][victim-1]
            assert a['health']==31 and a['state']==0 and observed['size_finished']['links'][victim-1]['size']==0,observed['size_finished']
            assert not observed['size_finished']['failures'],observed['size_finished']
            break
    if args.jar:
        if frame>=1420 and 'jar_setup' not in observed:
            w=request('smb2_coop_world');source=w['actors'][args.jar-1]['room']
            assert w['actors'][args.jar-1]['level']==1,w
            terrain=bytes.fromhex(request('smb2_coop_room',room=source,addr=0x6000,len=2400)['hex'])
            jars=[i for i,t in enumerate(terrain) if t==(0x73 if args.jar_generic else 0x6f)]
            observed['jar_setup']={'world':w,'jars':jars}
            assert jars,observed['jar_setup']
            offset=jars[0];jar_x=(offset//240)*256+(offset%16)*16;jar_y=((offset%240)//16)*16-32
            observed['jar_setup']['position']=[jar_x,jar_y]
            request('smb2_coop_actor',player=args.jar,x=jar_x,y=jar_y)
            if args.jar_peer:request('smb2_coop_actor',player=jar_peer,x=jar_x,y=jar_y)
        if frame>=1550 and 'inside_jar' not in observed:
            observed['inside_jar']=request('smb2_coop_world')
            actor=observed['inside_jar']['actors'][args.jar-1]
            assert actor['area']==(4 if args.jar_generic else 3) and actor['subarea']==(1 if args.jar_generic else 0) and actor['x']==(2680 if args.jar_generic else 120) and 0<=actor['y']<240,observed['inside_jar']
            request('save_state',path=str(out/'inside-jar.cycstate'))
            request('screenshot',layer='picture',path=str(out/'inside-jar.png'))
        if args.jar_peer and frame>=1610 and 'shared_jar' not in observed:
            observed['shared_jar']=request('smb2_coop_world')
            one=observed['shared_jar']['actors'][args.jar-1];two=observed['shared_jar']['actors'][jar_peer-1]
            assert one['room']==two['room']!=source,observed['shared_jar']
            jar_room=one['room']
            observed['jar_objects']=request('smb2_coop_objects',room=jar_room)
            authored=[o['source'] for o in observed['jar_objects']['objects'] if o['source']<128]
            assert authored and len(authored)==len(set(authored)),observed['jar_objects']
            if not args.jar_generic:assert len([o for o in observed['jar_objects']['objects'] if o['type']==0x3d])==1
        if args.key and frame>=1560 and 'key_setup' not in observed:
            w=request('smb2_coop_world')
            key_room=w['actors'][1]['room']
            key=next(o for o in request('smb2_coop_objects',room=key_room)['objects'] if o['type']==0x3d)
            observed['key_setup']={'world':w,'key':key}
            request('smb2_coop_actor',player=2,x=key['x'],y=key['y']-32)
        if args.key and frame>=1640 and 'key_picked' not in observed:
            observed['key_picked']=request('smb2_coop_world')
            a=observed['key_picked']['actors'][1]
            assert a['holding'],observed['key_picked']
            key=next(o for o in request('smb2_coop_objects',room=a['room'])['objects'] if o['slot']==a['carried'])
            assert key['type']==0x3d and key['carried'],key
            request('save_state',path=str(out/'key-carried.cycstate'))
        if frame>=1650 and 'jar_leaving' not in observed:
            observed['jar_leaving']=request('smb2_coop_world')
            jar_exit_checkpoint(args.jar,'jar-leaving.cycstate')
        if frame>=1750 and 'jar_return' not in observed:
            observed['jar_return']=request('smb2_coop_world')
            actor=observed['jar_return']['actors'][args.jar-1]
            assert actor['room']==source and actor['area']==0 and actor['x']==jar_x and abs(actor['y']-jar_y)<=16,observed['jar_return']
            assert observed['jar_return']['failures']==0,observed['jar_return']
            if args.key:
                rooms=[request('smb2_coop_objects',room=r) for r in range(observed['jar_return']['rooms'])]
                observed['key_cross_rooms']=rooms
                keys=[(r['room'],o) for r in rooms for o in r['objects'] if o['type']==0x3d and o['state']==1]
                ghosts=[(r['room'],o) for r in rooms for o in r['objects'] if o['type']==0x17 and o['state']==1]
                assert len(keys)==1 and keys[0][0]==actor['room'] and actor['holding'],(actor,keys)
                assert len(ghosts)==1 and ghosts[0][0]==actor['room'],(actor,ghosts)
                key_id=keys[0][1]['key']
                assert key_id and ghosts[0][1]['pursuing']==key_id and ghosts[0][1]['target']==2,ghosts
                earlier=next(o for o in observed['jar_objects']['objects'] if o['type']==0x17)
                assert 0<ghosts[0][1]['updates']-earlier['updates']<=observed['jar_return']['steps']-observed['shared_jar']['steps']+1
            if args.jar_peer:
                assert observed['jar_return']['actors'][jar_peer-1]['room']==jar_room,observed['jar_return']
                request('save_state',path=str(out/'jar-separated.cycstate'))
            else:break
        if args.jar_peer and frame>=1760 and 'peer_leaving' not in observed:
            observed['peer_leaving']=request('smb2_coop_world')
            jar_exit_checkpoint(jar_peer,'jar-peer-leaving.cycstate')
        if args.jar_peer and frame>=1860 and 'peer_return' not in observed:
            observed['peer_return']=request('smb2_coop_world')
            actor=observed['peer_return']['actors'][jar_peer-1]
            assert actor['room']==source and actor['x']==jar_x and abs(actor['y']-jar_y)<=16,observed['peer_return']
            request('smb2_coop_actor',player=args.jar,x=jar_x,y=jar_y)
        if args.key and frame>=1890 and 'key_thrown' not in observed:
            observed['key_thrown']=request('smb2_coop_world')
            assert not observed['key_thrown']['actors'][1]['holding'],observed['key_thrown']
            request('smb2_coop_actor',player=2,x=jar_x-64,y=jar_y)
        if args.key and frame>=1920 and 'handoff_setup' not in observed:
            objects=request('smb2_coop_objects',room=source)['objects']
            key=next(o for o in objects if o['key']==key_id and o['type']==0x3d and o['state']==1)
            request('smb2_coop_actor',player=3,x=key['x'],y=key['y']-32)
            observed['handoff_setup']={'world':request('smb2_coop_world'),'key':key}
        if args.key and frame>=1925 and 'empty_jar_reentry' not in observed:
            request('smb2_coop_actor',player=2,x=jar_x,y=jar_y)
            observed['empty_jar_reentry']=request('smb2_coop_world')
        if args.key and frame>=2000 and 'key_handoff' not in observed:
            observed['key_handoff']=request('smb2_coop_world')
            a=observed['key_handoff']['actors'][2]
            assert a['holding'] and a['room']==source,observed['key_handoff']
            objects=request('smb2_coop_objects',room=source)['objects']
            key=next(o for o in objects if o['slot']==a['carried'])
            ghost=next(o for o in objects if o['pursuing']==key_id and o['type']==0x17)
            assert key['key']==key_id and ghost['target']==3,(key,ghost)
            observed['handoff_ghost']=ghost
            request('smb2_coop_actor',player=4,x=ghost['x'],y=ghost['y'])
            request('save_state',path=str(out/'key-handoff.cycstate'))
        if args.key and frame>=2015 and 'ghost_target' not in observed:
            objects=request('smb2_coop_objects',room=source)['objects']
            ghost=next(o for o in objects if o['pursuing']==key_id and o['type']==0x17)
            observed['ghost_target']=ghost
            assert ghost['target']==3 and ghost['updates']>observed['handoff_ghost']['updates'],ghost
        if args.jar_peer and frame>=2030 and 'jar_reentry' not in observed:
            observed['jar_reentry']=request('smb2_coop_world')
            assert observed['jar_reentry']['actors'][args.jar-1]['room']==jar_room,observed['jar_reentry']
            objects=request('smb2_coop_objects',room=jar_room)
            observed['jar_reentry_objects']=objects
            authored=[o['source'] for o in objects['objects'] if o['source']<128]
            assert len(authored)==len(set(authored)),objects
            if not args.jar_generic:assert len([o for o in objects['objects'] if o['type']==0x3d])==(0 if args.key else 1)
            request('save_state',path=str(out/'jar-reentered.cycstate'))
            if not args.key:break
            assert not any(o['type']==0x17 for o in objects['objects']),objects
            terrain=bytes.fromhex(request('smb2_coop_room',room=source,addr=0x6000,len=2400)['hex'])
            locks=[i for i,t in enumerate(terrain) if t==0x50]
            if not locks:
                # This level's authored lock is in its interior area.
                request('smb2_coop_actor',player=3,area=1)
                lock_room=request('smb2_coop_world')['actors'][2]['room']
                terrain=bytes.fromhex(request('smb2_coop_room',room=lock_room,addr=0x6000,len=2400)['hex'])
                locks=[i for i,t in enumerate(terrain) if t==0x50]
            else:lock_room=source
            observed['lock_tiles']=locks
            assert locks,'No authored locked door in the checked areas'
            lock=locks[0];lx=(lock//240)*256+(lock%16)*16;ly=((lock%240)//16)*16-16
            request('menu',**{'open':True})
            request('smb2_coop_actor',player=3,x=lx,y=ly)
            observed['key_lock_setup']=request('smb2_coop_world')
            request('save_state',path=str(out/'key-lock-pending.cycstate'))
            request('menu',**{'open':False})
        if args.key and frame>=2180 and 'key_unlocked' not in observed:
            observed['key_unlocked']=request('smb2_coop_world')
            a=observed['key_unlocked']['actors'][2]
            assert a['room']!=lock_room and not a['holding'] and observed['key_unlocked']['key_used']==1,observed['key_unlocked']
            assert int(request('smb2_coop_room',room=lock_room,addr=0x6000+lock,len=1)['hex'],16)==0x83
            rooms=[request('smb2_coop_objects',room=r) for r in range(observed['key_unlocked']['rooms'])]
            assert not any(o['type']==0x3d and o['state']==1 for r in rooms for o in r['objects']),rooms
            assert observed['key_unlocked']['failures']==0,observed['key_unlocked']
            request('screenshot',layer='picture',path=str(out/'key-unlocked.png'))
            request('smb2_coop_actor',player=1,x=lx,y=ly)
            request('save_state',path=str(out/'key-unlocked.cycstate'))
        if args.key and frame>=2350 and 'shared_unlock' not in observed:
            observed['shared_unlock']=request('smb2_coop_world')
            one=observed['shared_unlock']['actors'][0];three=observed['shared_unlock']['actors'][2]
            assert one['room']==three['room']!=lock_room and not one['holding'],observed['shared_unlock']
            assert observed['shared_unlock']['key_used']==1 and not observed['shared_unlock']['failures'],observed['shared_unlock']
            break
    if args.subspace:
        seat=args.subspace
        if frame>=1420+subspace_delay and 'potion_setup' not in observed:
            if seat!=1:request('smb2_coop_actor',player=seat,area=2)
            w=request('smb2_coop_world');room=w['actors'][seat-1]['room']
            assert w['actors'][seat-1]['area']==2,w
            terrain=bytes.fromhex(request('smb2_coop_room',room=room,addr=0x6000,len=2400)['hex'])
            potions=[i for i,t in enumerate(terrain) if t==0x49]
            mushrooms=[i for i,t in enumerate(terrain) if t in (0x41,0x42)]
            observed['potion_setup']={'world':w,'potions':potions,'mushrooms':mushrooms}
            assert potions and mushrooms,observed['potion_setup']
            offset=min(potions,key=lambda i:abs((i%16)*16+(i//240)*256-((mushrooms[0]%16)*16+(mushrooms[0]//240)*256)))
            x=(offset//240)*256+(offset%16)*16;y=((offset%240)//16)*16-16
            observed['potion_setup']['position']=[x,y]
            request('smb2_coop_actor',player=seat,x=x,y=y)
            prior=w['actors'][subspace_fallen-1]
            request('smb2_coop_actor',player=subspace_fallen,y=prior['y']+512,state=7)
        if args.subspace_peer and frame>=1460 and 'peer_setup' not in observed:
            request('smb2_coop_actor',player=3,area=2)
            offset=max(observed['potion_setup']['potions'])
            peer_x=(offset//240)*256+(offset%16)*16;peer_y=((offset%240)//16)*16-16
            request('smb2_coop_actor',player=3,x=peer_x,y=peer_y)
            observed['peer_setup']=request('smb2_coop_world')
        if args.subspace_peer=='overlap' and frame>=1750 and 'peer_relocated' not in observed:
            assert request('smb2_coop_world')['actors'][2]['holding']
            x,y=observed['potion_setup']['position']
            request('smb2_coop_actor',player=3,x=x,y=y)
            observed['peer_relocated']=request('smb2_coop_world')
        if args.subspace_peer and frame>=(1860 if args.subspace_peer=='separate' else 2030) and 'peer_door' not in observed:
            objects=request('smb2_coop_objects',room=room)
            observed['peer_door']=objects
            door=min((o for o in objects['objects'] if o['type']==0x3c and o['state']==1),key=lambda o:abs(o['x']-(peer_x if args.subspace_peer=='separate' else observed['potion_setup']['position'][0])))
            request('smb2_coop_actor',player=3,x=door['x'],y=door['y'])
        if frame>=1550+subspace_delay and 'potion_pulled' not in observed:
            observed['potion_pulled']=request('smb2_coop_world')
            observed['potion_objects']=request('smb2_coop_objects',room=room)
            assert observed['potion_pulled']['actors'][seat-1]['holding'],observed['potion_pulled']
            carrier=observed['potion_pulled']['actors'][seat-1]
            potion=next(o for o in observed['potion_objects']['objects'] if o['slot']==carrier['carried'])
            assert potion['type']==0x3e and potion['x']==carrier['x'] and abs(potion['y']-carrier['y'])<32,(potion,carrier)
        if frame>=1810+subspace_delay and 'potion_door' not in observed:
            objects=request('smb2_coop_objects',room=room)
            observed['potion_door']=objects
            door=next(o for o in objects['objects'] if o['type']==0x3c and o['state']==1)
            request('smb2_coop_actor',player=seat,x=door['x'],y=door['y'])
            if args.carried_subspace:
                request('smb2_coop_actor',player=3,area=observed['potion_pulled']['actors'][seat-1]['area'],x=door['x'],y=door['y'])
                request('smb2_coop_actor',player=seat,x=door['x'],y=door['y']-32)
        if frame>=(2040 if args.carried_subspace else 1940)+subspace_delay and 'in_subspace' not in observed:
            observed['in_subspace']=request('smb2_coop_world')
            actor=observed['in_subspace']['actors'][seat-1]
            assert actor['subarea']==2 and actor['return_room']==room+1,observed['in_subspace']
            audio=request('smb2_coop_audio');observed['subspace_audio']=audio
            assert audio['active'] and not audio['failures'],audio
            music_actor=observed['in_subspace']['actors'][0]
            assert audio['music_room']==(music_actor['level']<<8|music_actor['room']),audio
            voice=next(v for v in audio['voices'] if v['room']==actor['room'])
            assert voice['music']==0x20,voice
            if seat==1:
                assert voice['channels']==31,voice
                assert any(v['music']==1 and v['room']!=actor['room'] for v in audio['voices']),audio
            observed['subspace_objects']=request('smb2_coop_objects',room=actor['room'])
            if args.carried_subspace:
                assert observed['in_subspace']['links'][2]['held_by']==seat,observed['in_subspace']
                assert observed['in_subspace']['actors'][2]['room']==actor['room'],observed['in_subspace']
                request('save_state',path=str(out/'subspace-carried.cycstate'))
            else:
                mushroom=next(o for o in observed['subspace_objects']['objects'] if o['type']==0x3f)
                request('smb2_coop_actor',player=seat,x=mushroom['x'],y=mushroom['y']-32)
                # Native B pickup and the mushroom handler apply the upgrade.
                request('save_state',path=str(out/'mushroom-pickup-pending.cycstate'))
            request('screenshot',layer='picture',path=str(out/'subspace.png'))
        if args.carried_subspace and frame>=2150 and 'subspace_release' not in observed:
            observed['subspace_release']=request('smb2_coop_world')
            assert not observed['subspace_release']['links'][2]['held_by'],observed['subspace_release']
            assert all(a['subarea']==2 and a['subspace_timer']>0 for a in observed['subspace_release']['actors'][1:3]),observed['subspace_release']
            request('save_state',path=str(out/'subspace-released.cycstate'))
        if not args.carried_subspace and frame>=2100+subspace_delay and 'shared_upgrade' not in observed:
            observed['shared_upgrade']=request('smb2_coop_world')
            assert all(a['max_health']==1 and a['health']==0x2f for a in observed['shared_upgrade']['actors']),observed['shared_upgrade']
            assert observed['shared_upgrade']['actors'][subspace_fallen-1]['fallen'],observed['shared_upgrade']
            request('save_state',path=str(out/'subspace-upgrade.cycstate'))
        if args.subspace_peer and frame>=2150 and 'peer_visit' not in observed:
            observed['peer_visit']=request('smb2_coop_world')
            one,two=observed['peer_visit']['actors'][1:3]
            assert one['subarea']==two['subarea']==2,observed['peer_visit']
            assert one['return_room']==two['return_room']==room+1,observed['peer_visit']
            objects=request('smb2_coop_objects',room=two['room'])
            observed['peer_subspace_objects']=objects
            if args.subspace_peer=='separate':
                assert one['room']!=two['room'],observed['peer_visit']
                mushroom=next(o for o in objects['objects'] if o['type']==0x3f and o['state']==1)
                request('smb2_coop_actor',player=3,x=mushroom['x'],y=mushroom['y']-32)
            else:
                assert one['room']==two['room'] and two['subspace_timer']>one['subspace_timer'],observed['peer_visit']
                assert not any(o['type']==0x3f and o['state']==1 for o in objects['objects']),objects
        if args.subspace_peer and frame>=2200 and 'peer_result' not in observed:
            observed['peer_result']=request('smb2_coop_world')
            cap=2 if args.subspace_peer=='separate' else 1
            assert all(a['max_health']==cap and a['health']==0x1f+cap*16 for a in observed['peer_result']['actors']),observed['peer_result']
            request('save_state',path=str(out/'subspace-overlap.cycstate'))
        if frame>=2420+subspace_delay and 'first_return' not in observed:
            observed['first_return']=request('smb2_coop_world')
            if args.subspace_peer=='overlap':
                assert observed['first_return']['actors'][1]['subarea']==0 and observed['first_return']['actors'][2]['subarea']==2,observed['first_return']
        if frame>=(2600 if args.subspace_peer or args.carried_subspace else 2420)+subspace_delay and 'subspace_return' not in observed:
            observed['subspace_return']=request('smb2_coop_world')
            assert observed['subspace_return']['actors'][seat-1]['room']==room,observed['subspace_return']
            assert observed['subspace_return']['failures']==0,observed['subspace_return']
            audio=request('smb2_coop_audio');observed['return_audio']=audio
            assert audio['active'] and not audio['failures'],audio
            music_actor=observed['subspace_return']['actors'][0]
            assert audio['music_room']==(music_actor['level']<<8|music_actor['room']),audio
            if seat==1:assert next(v for v in audio['voices'] if v['room']==audio['music_room'])['music']==1,audio
            if args.subspace_peer or args.carried_subspace:
                assert observed['subspace_return']['actors'][2]['room']==room and observed['subspace_return']['actors'][2]['return_room']==0,observed['subspace_return']
            if args.subspace_retry:
                observed['upgrade_flags']=request('read_ram',addr=0x4fb,len=2)['hex']
                for a in observed['subspace_return']['actors']:
                    if not a['fallen']:request('smb2_coop_actor',player=a['seat'],y=a['y']+512,state=7)
                request('save_state',path=str(out/'upgrade-wipe-pending.cycstate'))
            else:break
        if args.subspace_retry and 'subspace_return' in observed and frame>=3000 and 'upgrade_retry' not in observed:
            w=request('smb2_coop_world')
            if w['ready'] and w['steps']<observed['subspace_return']['steps']:
                observed['upgrade_retry']=w
                assert w['lives']==observed['subspace_return']['lives']-1 and not w['failures'],w
                cap=observed['subspace_return']['actors'][0]['max_health']
                assert all(not a['fallen'] and a['max_health']==cap and a['health']==31+16*cap for a in w['actors']),w
                assert [a['character'] for a in w['actors']]==[a['character'] for a in observed['subspace_return']['actors']],w
                assert request('read_ram',addr=0x4fb,len=2)['hex']==observed['upgrade_flags']
                # Force native warp entry, as in --warp; do not set its outcome.
                request('smb2_coop_actor',player=3,y=(w['actors'][2]['y']&~15)+15,state=4)
                request('save_state',path=str(out/'upgrade-warp-pending.cycstate'))
        if args.subspace_retry and 'upgrade_retry' in observed and frame>=4000:
            w=request('smb2_coop_world')
            if w['ready'] and all(a['level']==9 for a in w['actors']):
                observed['upgrade_stage_reset']=w
                assert not w['failures'] and w['lives']==observed['upgrade_retry']['lives'],w
                assert all(not a['fallen'] and a['max_health']==0 and a['health']==31 for a in w['actors']),w
                assert request('read_ram',addr=0x4fb,len=2)['hex']=='0000'
                break
    if args.progress and frame>=1420 and 'campaign_setup' not in observed:
        observed['campaign_setup']=request('smb2_coop_world')
        fallen=3 if args.race or args.progress==2 else 2
        prior=observed['campaign_setup']['actors'][fallen-1]
        request('smb2_coop_actor',player=fallen,y=prior['y']+512,state=7)
        if args.progress!=1:request('smb2_coop_actor',player=args.progress,area=5,x=640,y=128,invulnerability=255)
    if args.warp and frame>=1500 and 'warp_setup' not in observed:
        observed['warp_setup']=request('smb2_coop_world')
        prior=observed['warp_setup']['actors'][args.warp-1]
        request('smb2_coop_actor',player=args.warp,y=(prior['y']&~15)+15,state=4)
    if args.warp and frame>=1580 and 'warp_card' not in observed:
        observed['warp_card']=request('smb2_coop_world')
        request('screenshot',layer='picture',path=str(out/'native-warp.png'))
        request('save_state',path=str(out/'native-warp.cycstate'))
    if args.warp and frame>=2600:
        observed['after_warp']=request('smb2_coop_world')
        request('screenshot',layer='picture',path=str(out/'after-warp.png'))
        assert observed['after_warp']['ready'],observed['after_warp']
        break
    if args.progress==1 and frame>=1500 and 'primary_outdoor' not in observed:
        observed['primary_outdoor']=request('smb2_coop_world')
        terrain=bytes.fromhex(request('read_ram',addr=0x6000,len=2400)['hex'])
        pointers=bytes.fromhex(request('read_ram',addr=0x51d,len=20)['hex'])
        observed['outdoor_pointers']=pointers.hex()
        outdoor_door=door_to(terrain,pointers,3)
    if args.progress==1 and frame>=1594 and 'primary_outdoor_door' not in observed:
        request('smb2_coop_actor',player=1,x=(outdoor_door//240)*256+(outdoor_door%16)*16,
                y=((outdoor_door%240)//16)*16-16,invulnerability=255)
        observed['primary_outdoor_door']=request('smb2_coop_world')
    if args.progress==1 and frame>=1640 and 'primary_cave' not in observed:
        observed['primary_cave']=request('smb2_coop_world')
        terrain=bytes.fromhex(request('read_ram',addr=0x6000,len=2400)['hex'])
        pointers=bytes.fromhex(request('read_ram',addr=0x51d,len=20)['hex'])
        observed['cave_pointers']=pointers.hex()
        cave_door=door_to(terrain,pointers,5)
    if args.progress==1 and frame>=1694 and 'primary_cave_door' not in observed:
        request('smb2_coop_actor',player=1,x=(cave_door//240)*256+(cave_door%16)*16,
                y=((cave_door%240)//16)*16-16,invulnerability=255)
        observed['primary_cave_door']=request('smb2_coop_world')
    if args.progress==1 and frame>=1810 and 'primary_boss_room' not in observed:
        observed['primary_boss_room']=request('smb2_coop_world')
        assert observed['primary_boss_room']['actors'][0]['area']==5,observed['primary_boss_room']
        request('smb2_coop_actor',player=1,x=640,y=128,invulnerability=255)
    if args.progress and frame>=1450+progress_delay and 'boss_setup' not in observed:
        world_state=request('smb2_coop_world')
        boss_room=world_state['actors'][args.progress-1]['room']
        observed['boss_setup']=request('smb2_coop_objects',room=boss_room)
        boss=next(o for o in observed['boss_setup']['objects'] if o['type']==0x1c)
        request('smb2_coop_object',room=boss_room,slot=boss['slot'],health=0,state=2)
    if args.progress and frame>=1510+progress_delay and 'crystal_setup' not in observed:
        observed['crystal_setup']=request('smb2_coop_objects',room=boss_room)
        crystal=next(o for o in observed['crystal_setup']['objects'] if o['type']==0x44 and o['state']==1)
        request('smb2_coop_object',room=boss_room,slot=crystal['slot'],carry_by=args.progress)
    if args.progress and frame>=1680+progress_delay and 'mouth_entry' not in observed:
        observed['mouth_entry']=request('smb2_coop_world')
        nodes=request('smb2_coop_objects',room=boss_room)['objects']
        hawk=next(o for o in nodes if o['type'] in (0x42,0x43))
        observed['hawk']=hawk
        observed['mouth_open']=int(request('smb2_coop_room',room=boss_room,addr=0x4b5,len=1)['hex'],16)
        request('smb2_coop_actor',player=args.progress,x=hawk['x']+8,y=hawk['y']+16,invulnerability=255)
    if args.progress and not args.race and frame>=1700+progress_delay and 'exit_intruder' not in observed:
        intruder=3 if args.progress==4 else 4
        request('smb2_coop_actor',player=intruder,area=5,x=hawk['x'],y=hawk['y']+16,invulnerability=255)
        observed['exit_intruder']=request('smb2_coop_world')
        request('save_state',path=str(out/'claimed-exit.cycstate'))
    if args.race and frame>=1705 and 'race_setup' not in observed:
        size=int(request('smb2_coop_room',room=boss_room,addr=0x4b5,len=1)['hex'],16)
        if 0<size<=12:
            request('menu',**{'open':True})
            size=int(request('smb2_coop_room',room=boss_room,addr=0x4b5,len=1)['hex'],16)
            assert 0<size<=16,size
            race_world=request('smb2_coop_world')
            warper=4 if args.progress==2 else 2
            actor=race_world['actors'][warper-1]
            # Both handlers finish after exactly `size` native updates.
            # Set only the jar-entry prerequisite, never either success mode.
            request('smb2_coop_actor',player=warper,state=4,y=(actor['y']&~15)+((16-size)&15))
            observed['race_setup']={'remaining':size,'world':race_world,'warper':warper}
            request('save_state',path=str(out/'simultaneous.cycstate'))
            request('menu',**{'open':False})
    if args.race and 'race_setup' in observed and 'race_outcome' not in observed:
        result=request('smb2_coop_world')
        if result['progressing']:
            observed['race_outcome']=result
            observed['boss_exit_mode']=int(request('smb2_coop_room',room=boss_room,addr=0x4ec,len=1)['hex'],16)
    if args.progress and frame>=1900+progress_delay and 'bonus' not in observed:
        observed['bonus']=request('smb2_coop_world')
        request('screenshot',layer='picture',path=str(out/('native-transition.png' if args.race else 'native-bonus.png')))
        request('save_state',path=str(out/('native-transition.cycstate' if args.race else 'native-bonus.cycstate')))
    if args.progress and frame>=2100+progress_delay and 'wrong_input' not in observed:
        observed['wrong_input']=request('read_ram',addr=0x29,len=3)
    if args.progress and frame>=2280+progress_delay and 'owner_input' not in observed:
        observed['owner_input']=request('read_ram',addr=0x29,len=3)
    if args.progress and frame>=3150+progress_delay:
        observed['next_stage']=request('smb2_coop_world')
        request('screenshot',layer='picture',path=str(out/'next-stage.png'))
        assert observed['next_stage']['ready'],observed['next_stage']
        break
    if deaths_mode and frame>=1480 and 'individual_death' not in observed:
        observed['individual_death']=request('smb2_coop_world')
        observed['lives_individual']=int(request('read_ram',addr=0x4ed,len=1)['hex'],16)
        request('save_state',path=str(out/'individual-death.cycstate'))
        for actor in observed['individual_death']['actors']:
            if actor['seat']!=args.first_fallen:request('smb2_coop_actor',player=actor['seat'],y=actor['y']+512,state=7)
    if args.game_over and frame>=1900 and 'gameover_menu' not in observed:
        observed['gameover_menu']=request('smb2_coop_world')
        request('screenshot',layer='picture',path=str(out/'native-gameover.png'))
        request('save_state',path=str(out/'native-gameover.cycstate'))
    if args.game_over=='new' and frame>=2910 and 'new_selection' not in observed:
        observed['new_selection']=request('smb2_coop_state')
        observed['unspawned']=request('smb2_coop_world')
        request('screenshot',layer='picture',path=str(out/'new-roster.png'))
    if deaths_mode and frame>=(3900 if args.game_over=='new' else 3000 if args.game_over else 2150):
        observed['retry']=request('smb2_coop_world')
        observed['lives_retry']=int(request('read_ram',addr=0x4ed,len=1)['hex'],16)
        request('screenshot',layer='picture',path=str(out/'retry.png'))
        break
    if rooms_mode and frame>=1520 and 'separated' not in observed:
        observed['separated']=request('smb2_coop_world')
        if args.audio:
            a=request('smb2_coop_audio');observed['audio_separate']=a
            assert a['active'] and not a['failures'] and a['rooms']==2 and a['music_room']==0,a
            # Both authored intro/outdoor headers use the overworld song.
            # Distinct-track routing is covered separately with Subspace.
            assert {v['room']:v['music'] for v in a['voices']}=={0:1,1:1},a
        request('screenshot',layer='picture',path=str(out/'separated.png'))
        request('smb2_coop_actor',player=1,x=dx,y=dy,invulnerability=255)
        if args.audio:request('save_state',path=str(out/'audio-separated.cycstate'))
        if pickup_mode:
            remote=observed['separated']['actors'][1]['room']
            grass_map=bytes.fromhex(request('smb2_coop_room',room=remote,addr=0x6000,len=2400)['hex'])
            grass=next(i for i,t in enumerate(grass_map) if t==0x44)
            gx=(grass//240)*256+(grass%16)*16
            gy=((grass%240)//16)*16-16
            observed['grass']={'room':remote,'index':grass,'original':grass_map[grass],'x':gx,'y':gy}
            request('smb2_coop_actor',player=2,x=gx,y=gy,invulnerability=255)
    if pickup_mode and frame>=1620 and 'pulled' not in observed:
        observed['pulled']=request('smb2_coop_world')
        observed['grass']['pulled']=bytes.fromhex(request('smb2_coop_room',room=remote,addr=0x6000+grass,len=1)['hex'])[0]
        request('screenshot',layer='picture',path=str(out/'pulled.png'))
        if args.transfer:
            nodes=request('smb2_coop_objects',room=remote)['objects']
            carrier=observed['pulled']['actors'][1]
            item=next(o for o in nodes if o['slot']==carrier['carried'])
            observed['transferred_type']=item['type']
            # The outdoor area's first door leads back into the occupied intro.
            door=door_offsets(grass_map)[0]
            tx=(door//240)*256+(door%16)*16
            ty=((door%240)//16)*16-16
            observed['return_door']=[tx,ty]
            request('smb2_coop_actor',player=2,x=tx,y=ty,invulnerability=255)
    if args.transfer and frame>=1850 and 'transfer_first' not in observed:
        observed['transfer_first']=request('smb2_coop_world')
        observed['transfer_first_objects']=[request('smb2_coop_objects',room=r) for r in range(observed['transfer_first']['rooms'])]
        request('save_state',path=str(out/'first-transfer.cycstate'))
        request('smb2_coop_actor',player=2,x=dx,y=dy,invulnerability=255)
    if rooms_mode and frame>=1462 and 'door_input' not in observed:
        observed['door_input']=request('smb2_coop_world')
    if args.pool and frame>=1675 and 'during_p1_door' not in observed:
        observed['during_p1_door']=request('smb2_coop_world')
    if rooms_mode and frame>=(2220 if args.transfer else 1980 if pickup_mode else 1780) and 'reunited' not in observed:
        if pickup_mode:
            # Both native door returns can leave their players against the
            # same left wall. Separate the observer so the object's position
            # actually distinguishes its carrier from the room's anchor.
            request('menu',**{'open':True})
            carrier=request('smb2_coop_world')['actors'][1]
            request('smb2_coop_actor',player=1,x=carrier['x']+64,y=carrier['y'],invulnerability=255)
            prior=request('state')['frame']
            request('menu',**{'open':False})
            while request('state')['frame']<prior+4:time.sleep(.001)
        observed['reunited']=request('smb2_coop_world')
        request('screenshot',layer='picture',path=str(out/'reunited.png'))
        request('save_state',path=str(out/'rooms.cycstate'))
        if pickup_mode:
            observed['grass']['after_reunion']=bytes.fromhex(request('smb2_coop_room',room=remote,addr=0x6000+grass,len=1)['hex'])[0]
            carrier=observed['reunited']['actors'][1]
            slot=carrier['carried']
            item=next(o for o in request('smb2_coop_objects',room=remote)['objects'] if o['slot']==slot)
            observed['carried']={'seat':2,'holding':carrier['holding'],'slot':slot,
                'x':item['x'],'y':item['y'],'timer':item['carried']}
            if args.transfer:
                observed['transfer_second_objects']=[request('smb2_coop_objects',room=r) for r in range(observed['reunited']['rooms'])]
                # A different authored door enters a room that nobody has visited.
                door=door_offsets(grass_map)[1]
                tx=(door//240)*256+(door%16)*16
                ty=((door%240)//16)*16-16
                observed['new_room_door']=[tx,ty]
        if args.doors:
            shared=observed['reunited']['actors'][0]['room']
            terrain=bytes.fromhex(request('smb2_coop_room',room=shared,addr=0x6000,len=2400)['hex'])
            door=next(i for i,t in enumerate(terrain) if t==0x51)
            door_x=(door//240)*256+(door%16)*16
            door_y=((door%240)//16)*16-16
        if args.audio:
            a=request('smb2_coop_audio');observed['audio_reunion']=a
            assert a['music_room']==1 and a['rooms']==2 and not a['failures'],a
            assert next(v for v in a['voices'] if v['room']==1)['channels']==31,a
            request('smb2_coop_actor',player=1,y=observed['reunited']['actors'][0]['y']+512,state=7)
        elif not args.pool and not args.transfer and not args.doors:break
        if args.pool:
            for seat in (3,4):request('smb2_coop_actor',player=seat,x=dx,y=dy,invulnerability=255)
    if args.transfer and frame>=2354 and 'new_room_setup' not in observed:
        tx,ty=observed['new_room_door']
        request('smb2_coop_actor',player=2,x=tx,y=ty,invulnerability=255)
        observed['new_room_setup']=request('smb2_coop_world')
    if args.transfer and frame>=2363 and 'new_room_input' not in observed:
        observed['new_room_input']=request('smb2_coop_world')
    if args.transfer and frame>=2550:
        observed['transfer_new_room']=request('smb2_coop_world')
        observed['transfer_new_room_objects']=[request('smb2_coop_objects',room=r) for r in range(observed['transfer_new_room']['rooms'])]
        request('screenshot',layer='picture',path=str(out/'carried-new-room.png'))
        break
    if args.doors and frame>=1964 and 'door_setup' not in observed:
        for seat in (1,2):request('smb2_coop_actor',player=seat,x=door_x,y=door_y,invulnerability=255)
        # Force the stale holding fields left when a carried key has expired.
        # This checks cleanup, not the actual key-use/lock interaction.
        request('write_ram',addr=0x51+6,val=0)
        request('write_ram',addr=0x90+6,val=0x3d)
        request('write_ram',addr=0x42d,val=6)
        request('write_ram',addr=0x9c,val=1)
        observed['door_setup']=request('smb2_coop_world')
    if args.doors and frame>=1975 and 'second_door_setup' not in observed:
        request('smb2_coop_actor',player=2,x=door_x,y=door_y,invulnerability=255)
        observed['second_door_setup']=request('smb2_coop_world')
    if args.doors and frame>=1990 and 'overlapping_doors' not in observed:
        observed['overlapping_doors']=request('smb2_coop_world')
        observed['door_objects']=request('smb2_coop_objects',room=shared)
        request('save_state',path=str(out/'overlapping-doors.cycstate'))
    if args.doors and frame>=2130:
        observed['doors_complete']=request('smb2_coop_world')
        break
    if args.pool and frame>=2120 and 'pool_setup' not in observed:
        observed['pool_setup']=request('smb2_coop_world')
        shared=observed['pool_setup']['actors'][0]['room']
        assert all(a['room']==shared for a in observed['pool_setup']['actors']),observed['pool_setup']
        for seat,x in enumerate((400,432,464,496),1):
            request('smb2_coop_actor',player=seat,x=x,y=176,invulnerability=1)
    if args.pool and frame>=2132 and 'character_lineup' not in observed:
        observed['character_lineup']=request('smb2_coop_world')
        request('screenshot',layer='picture',path=str(out/'character-lineup.png'))
        if args.contacts:
            request('menu',**{'open':True})
            objects=request('smb2_coop_objects',room=shared)['objects']
            target=next(o for o in objects if o['type']==1 and o['state']==1 and 200<o['x']<1500)
            observed['contact_target']=target
            for o in objects:
                if o['slot']!=target['slot']:request('smb2_coop_object',room=shared,slot=o['slot'],state=0)
            for seat in range(1,5):
                request('smb2_coop_actor',player=seat,x=target['x']+(4 if seat==args.contact_nearest else 6),y=target['y']-16,state=0,invulnerability=0)
            observed['contact_before']=request('smb2_coop_world')
            assert all(a['health']==31 for a in observed['contact_before']['actors']),observed['contact_before']
            request('save_state',path=str(out/'native-contacts-pending.cycstate'))
            request('menu',**{'open':False})
        else:
            for seat,x in enumerate((128,640,1152,1664),1):
                request('smb2_coop_actor',player=seat,x=x,y=160,invulnerability=255)
    if args.contacts and frame>=2140 and 'contact_after' not in observed:
        request('menu',**{'open':True})
        observed['contact_after']=request('smb2_coop_world')
        assert all(a['health']==15 for a in observed['contact_after']['actors']),observed['contact_after']
        target_after=next(o for o in request('smb2_coop_objects',room=shared)['objects'] if o['slot']==target['slot'])
        observed['contact_target_after']=target_after
        assert 0<target_after['updates']-target['updates']<=observed['contact_after']['steps']-observed['contact_before']['steps']+1
        assert observed['contact_after']['failures']==0,observed['contact_after']
        request('screenshot',layer='picture',path=str(out/'all-player-hostile-contact.png'))
        if args.heart:
            for seat in range(1,5):request('smb2_coop_actor',player=seat,x=target['x']-96,y=176,invulnerability=255)
            # Set the prerequisite kill count and defeat this real enemy;
            # native dead physics, EnemyDeathMaybe and pickup still execute.
            request('write_ram',addr=0x4ad,val=7)
            request('smb2_coop_object',room=shared,slot=target['slot'],health=0,state=2)
            observed['heart_defeat']=request('smb2_coop_world')
            request('save_state',path=str(out/'heart-defeat-pending.cycstate'))
            request('menu',**{'open':False})
            continue
        if not args.friendly_bomb:break
        # Reuse the undamaged setup. Replace one authored grass tile for direct
        # bomb access; the game's native pull, throw, countdown and blast run.
        request('load_state',path=str(out/'native-contacts-pending.cycstate'))
        objects=request('smb2_coop_objects',room=shared)['objects']
        for o in objects:request('smb2_coop_object',room=shared,slot=o['slot'],state=0)
        terrain=bytes.fromhex(request('read_ram',addr=0x6000,len=2400)['hex'])
        grass=next(i for i,t in enumerate(terrain) if t==0x44)
        gx=(grass//240)*256+(grass%16)*16;gy=((grass%240)//16)*16-16
        request('write_ram',addr=0x6000+grass,val=0x48)
        for seat in range(1,5):request('smb2_coop_actor',player=seat,x=gx if seat==1 else gx+96,y=gy,state=0,invulnerability=0)
        observed['bomb_setup']=request('smb2_coop_world')
        assert all(a['health']==31 for a in observed['bomb_setup']['actors']),observed['bomb_setup']
        request('menu',**{'open':False})
    if args.heart and frame>=2240 and 'heart_created' not in observed:
        request('menu',**{'open':True})
        objects=request('smb2_coop_objects',room=shared)['objects']
        observed['heart_created']=objects
        heart=next(o for o in objects if o['type']==0 and o['state']==1)
        assert int(request('read_ram',addr=0x4ad,len=1)['hex'],16)==0
        request('smb2_coop_actor',player=args.heart,x=heart['x'],y=heart['y']-16)
        observed['heart_pickup_setup']=request('smb2_coop_world')
        assert all(a['health']==15 for a in observed['heart_pickup_setup']['actors']),observed['heart_pickup_setup']
        request('save_state',path=str(out/'heart-pickup-pending.cycstate'))
        request('menu',**{'open':False})
    if args.heart and frame>=2260 and 'heart_collected' not in observed:
        observed['heart_collected']=request('smb2_coop_world')
        assert [a['health'] for a in observed['heart_collected']['actors']]==[31 if s==args.heart else 15 for s in range(1,5)],observed['heart_collected']
        assert all(a['max_health']==0 for a in observed['heart_collected']['actors']),observed['heart_collected']
        assert not any(o['type']==0 and o['state']==1 for o in request('smb2_coop_objects',room=shared)['objects'])
        assert not observed['heart_collected']['failures'],observed['heart_collected']
        request('screenshot',layer='picture',path=str(out/'heart-collected.png'))
        break
    if args.friendly_bomb and frame>=2440 and 'bomb_pulled' not in observed:
        observed['bomb_pulled']=request('smb2_coop_world')
        assert observed['bomb_pulled']['actors'][0]['holding'],observed['bomb_pulled']
        bomb_slot=observed['bomb_pulled']['actors'][0]['carried']
        bomb=next(o for o in request('smb2_coop_objects',room=shared)['objects'] if o['slot']==bomb_slot)
        assert bomb['type']==0x37,bomb
    if args.friendly_bomb and frame>=2490 and 'bomb_result' not in observed:
        bomb=next((o for o in request('smb2_coop_objects',room=shared)['objects'] if o['slot']==bomb_slot),None)
        if bomb and bomb['state'] in (1,4):
            assert bomb['friendly']==1,bomb
            for seat in range(1,5):
                if seat!=1 or not bomb['carried']:
                    request('smb2_coop_actor',player=seat,x=bomb['x']+4,y=bomb['y']-16,state=0,invulnerability=0)
            if bomb['state']==4 and 'bomb_exploding' not in observed:
                observed['bomb_exploding']={'object':bomb,'world':request('smb2_coop_world')}
                request('save_state',path=str(out/'friendly-explosion.cycstate'))
            if 'bomb_exploding' in observed and request('smb2_coop_world')['steps']-observed['bomb_exploding']['world']['steps']>=12:
                observed['bomb_result']=request('smb2_coop_world')
                assert observed['bomb_result']['failures']==0,observed['bomb_result']
                assert all(a['health']==31 for a in observed['bomb_result']['actors']),observed['bomb_result']
                request('screenshot',layer='picture',path=str(out/'friendly-explosion.png'))
                request('menu',**{'open':True})
                request('write_ram',addr=0x6000+grass+16,val=0x1a)
                for seat in range(1,5):request('smb2_coop_actor',player=seat,x=gx if seat==3 else gx+96,y=gy,state=0,invulnerability=0)
                observed['spike_setup']=request('smb2_coop_world')
                request('save_state',path=str(out/'native-spike-pending.cycstate'))
                request('menu',**{'open':False})
    if args.friendly_bomb and 'spike_setup' in observed:
        spike=request('smb2_coop_world')
        if spike['steps']>=observed['spike_setup']['steps']+3:
            observed['spike_result']=spike
            assert [a['health'] for a in spike['actors']]==[31,31,15,31],spike
            assert spike['failures']==0,spike
            break
    if args.pool and not args.contacts and frame>=2200 and 'pool_before' not in observed:
        observed['pool_before']=request('smb2_coop_world')
        observed['objects_before']=request('smb2_coop_objects',room=shared)
        request('screenshot',layer='picture',path=str(out/'four-distant-views.png'))
    if args.pool and not args.contacts and frame>=2230 and 'pool_after' not in observed:
        observed['pool_after']=request('smb2_coop_world')
        observed['objects_after']=request('smb2_coop_objects',room=shared)
        for seat in (3,4):request('smb2_coop_actor',player=seat,x=128,y=160,invulnerability=255)
    if args.pool and not args.contacts and frame>=2320:
        observed['overlap']=request('smb2_coop_objects',room=shared)
        request('save_state',path=str(out/'pool.cycstate'))
        break
    if args.audio and frame>=1560 and 'audio_secondary_fx' not in observed:
        a=request('smb2_coop_audio');observed['audio_secondary_fx']=a
        v=next(v for v in a['voices'] if v['room']==1)
        assert not a['failures'] and v['secondary_frames']>0 and v['secondary_effects'][1]==1,a
    if args.audio and frame>=2120:
        a=request('smb2_coop_audio');w=request('smb2_coop_world');observed['audio_fallen']={'audio':a,'world':w}
        assert w['actors'][0]['fallen'] and not w['failures'] and not a['failures'],(w,a)
        assert a['music_room']==1 and next(v for v in a['voices'] if v['room']==1)['music']==1,a
        break
if rooms_mode or deaths_mode or args.progress or args.warp or args.subspace or args.jar or args.teammates or args.finale or args.four_rooms:
    request('menu',**{'open':True})
    before_restore=request('smb2_coop_world')
    if args.finale:observed['ending_memory_before']=request('read_ram',addr=0x6f3,len=1)['hex']
    request('save_state',path=str(out/'rooms-paused.cycstate'))
    if args.finale:request('write_ram',addr=0x6f3,val=int(observed['ending_memory_before'],16)^255)
    else:
        request('smb2_coop_actor',player=2,x=400)
        assert request('smb2_coop_world')['actors'][1]['x']==400
    request('load_state',path=str(out/'rooms-paused.cycstate'))
    restored=request('smb2_coop_world')
    if args.finale:assert request('read_ram',addr=0x6f3,len=1)['hex']==observed['ending_memory_before']
    assert {k:v for k,v in restored.items() if k!='id'}=={k:v for k,v in before_restore.items() if k!='id'}
    request('save_state',path=str(out/'rooms-restored.cycstate'))
    original_record=mod_record((out/'rooms-paused.cycstate').read_bytes(),b'super-mario-bros-2.coop.world')[1]
    restored_record=mod_record((out/'rooms-restored.cycstate').read_bytes(),b'super-mario-bros-2.coop.world')[1]
    assert original_record==restored_record
    if args.audio:
        def audio_record(path):
            data=path.read_bytes();at=32
            while at+8<=len(data):
                tag=data[at:at+4];n=struct.unpack_from('<I',data,at+4)[0];payload=data[at+8:at+8+n]
                if tag==b'MOUT' and payload[:64].split(b'\0')[0]==b'super-mario-bros-2.coop.audio':return payload[64:]
                at+=8+n
            raise AssertionError('Missing audio continuation')
        assert audio_record(out/'rooms-paused.cycstate')==audio_record(out/'rooms-restored.cycstate')
        observed['audio_save_load']='exact native driver, APU, filter and queued PCM record restored while paused'
    observed['save_load']='complete world record and actor state restored exactly while paused'
request('quit')
p.wait()
log.close()
(out/'observed.json').write_text(json.dumps(observed,indent=2))
print('World evidence:',out/'observed.json',flush=True)
assert observed['move']['failures']==0
before=observed['before']['actors'];moved=observed['move']['actors'];jump=observed['jump']['actors']
assert len(before)==4
assert before[0]['x']==moved[0]['x']
assert moved[1]['x']>before[1]['x']
assert jump[2]['y']!=moved[2]['y']
print('PASS: four native actors, P2-only horizontal movement and P3-only jump',flush=True)
if args.teammates:
    if args.teammate_size:
        assert 'size_finished' in observed,'Native grow must finish after the mid-animation throw'
        print('PASS: forced health adjustments run native shrink/grow while held; mid-animation throw preserves and finishes the change',flush=True)
    else:print('PASS: carried native death releases teammate; only the fallen seat waits and no team stock is spent' if args.teammate_death else 'PASS: native stand, B-button lift/carry/throw of a real teammate; carried save/load; no teammate health loss',flush=True)
if args.jar:
    print('PASS: authored jar entry and native above-top return keep other seats in their own room',flush=True)
    if args.jar_peer and not args.key:print('PASS: shared jar objects, staggered independent returns and cached re-entry without a duplicate key or authored actor',flush=True)
if args.key:
    assert 'shared_unlock' in observed,'Another player must use the opened door without a key'
    print('PASS: native key pickup/throw/handoff, original Phanto follows actual holder, cached jar stays consumed, and native unlock consumes one key for all players',flush=True)
if args.finale:
    assert 'ending_complete' in observed,'Native finale must reach its ending scenes'
    print('PASS: forced Wart health depletion runs native death/final door and shared ending through the sleeping sequence',flush=True)
if args.four_rooms:
    assert 'four_room_result' in observed,'All four authored rooms must stay live'
    print('PASS: four distinct live authored areas, shared actors updated once per step, independent composed pictures and complete paused save/load',flush=True)
if args.subspace:
    assert observed['subspace_return']['actors'][args.subspace-1]['return_room']==0
    print('PASS: carried teammate follows the native Subspace door, releases, and retains its independent timed return' if args.carried_subspace else 'PASS: native potion/door Subspace entry and timed independent return; mushroom handler upgrades/heals living and fallen teammates',flush=True)
    if args.subspace_peer:
        print('PASS: distinct Subspace windows and both upgrades' if args.subspace_peer=='separate' else 'PASS: shared cached Subspace, no duplicate upgrade, independent overlapping return timers',flush=True)
    if args.subspace_retry:
        assert 'upgrade_stage_reset' in observed,'Native stage advancement must reset stage-scoped upgrades'
        print('PASS: one-life native retry preserves stage upgrades and roster; native warp advancement resets upgrade capacity/consumption',flush=True)
if rooms_mode:
    sep=observed['separated']['actors'];joined=observed['reunited']['actors']
    assert observed['separated']['failures']==0 and observed['reunited']['failures']==0
    assert sep[0]['room']!=sep[1]['room'] and sep[0]['area']!=sep[1]['area']
    assert sep[0]['room']==sep[2]['room']==sep[3]['room']
    assert joined[0]['room']==joined[1]['room'] and joined[0]['room']!=joined[2]['room']
    print('PASS: P2 original-door transition, independently live rooms, and P1 native-door reunion',flush=True)
    if pickup_mode:
        assert observed['grass']['pulled']!=observed['grass']['original'],observed['grass']
        assert observed['grass']['after_reunion']==observed['grass']['pulled'],observed['grass']
        assert observed['carried']['holding'] and observed['carried']['timer'],observed['carried']
        assert observed['carried']['x']==joined[1]['x'],(observed['carried'],joined[1])
        assert joined[0]['x']!=joined[1]['x']
        print('PASS: native B-button grass pickup stays consumed after another player joins',flush=True)
        print('PASS: original carried object follows P2 after P1 joins the room',flush=True)
    if args.transfer:
        first=observed['transfer_first']['actors'][1]
        assert first['room']==observed['before']['actors'][0]['room'] and first['holding'],observed['transfer_first']
        third=observed['transfer_new_room']['actors'][1]
        assert third['room'] not in (first['room'],remote) and third['holding'],observed['transfer_new_room']
        for key,carrier in (('transfer_first_objects',first),('transfer_second_objects',joined[1]),('transfer_new_room_objects',third)):
            copies=[(r['room'],o) for r in observed[key] for o in r['objects'] if o['type']==observed['transferred_type']]
            assert len(copies)==1 and copies[0][0]==carrier['room'],(key,copies,carrier)
            assert copies[0][1]['slot']==carrier['carried'] and copies[0][1]['carried'],(key,copies,carrier)
        assert observed['transfer_first']['failures']==observed['transfer_new_room']['failures']==0
        print('PASS: one original carried object survives three door transfers, occupied cached rooms, a new room and simultaneous opposite-direction entry',flush=True)
if deaths_mode:
    fallen=observed['individual_death']['actors'];retry=observed['retry']['actors']
    assert observed['individual_death']['failures']==0 and observed['retry']['failures']==0
    assert [a['fallen'] for a in fallen]==[p==args.first_fallen for p in (1,2,3,4)],fallen
    assert observed['lives_individual']==observed['lives_before']
    assert observed['lives_retry']==(3 if args.game_over else observed['lives_before']-1),observed
    assert all(not a['fallen'] for a in retry),retry
    if not args.game_over or args.game_over=='continue':
        assert [a['character'] for a in retry]==[a['character'] for a in before]
    if args.game_over:
        assert observed['lives_before']==1 and observed['gameover_menu']['lives']==0,observed
        if args.game_over=='continue':
            assert observed['retry']['continues']==1 and observed['retry']['coins']==0,observed['retry']
            print('PASS: native game-over continue restores the party with one shared continue and retained characters',flush=True)
        else:
            assert not observed['new_selection']['complete'] and not observed['unspawned']['started'],observed['new_selection']
            assert [a['character'] for a in retry]==[3,0,2,1],observed['retry']
            assert observed['retry']['continues']==2,observed['retry']
            print('PASS: native new campaign requires a fresh sequential roster and supports a different P1 character',flush=True)
    else:print('PASS: native individual death waits without stock loss; full team wipe spends one life and retries all four with the same roster',flush=True)
if args.doors:
    doors=[o for o in observed['door_objects']['objects'] if o['type']==0x3c and o['state']==1]
    assert sorted(o['door_owner'] for o in doors)==[1,2],observed['door_objects']
    anim=observed['overlapping_doors']['actors']
    assert anim[0]['door_timer']>anim[1]['door_timer']>0,observed['overlapping_doors']
    completed=observed['doors_complete']
    assert completed['failures']==0 and all(a['room']==before[0]['room'] for a in completed['actors']),completed
    assert all(not a['lock'] and not a['door_timer'] for a in completed['actors']),completed
    assert not completed['actors'][0]['holding'],completed
    print('PASS: two overlapping original door animations keep separate entrants and complete both transitions',flush=True)
    print('PASS: forced stale ownership of an inactive carried item clears on room entry',flush=True)
if args.progress:
    fallen=3 if args.race or args.progress==2 else 2
    assert observed['mouth_entry']['actors'][fallen-1]['fallen'],observed['mouth_entry']
    assert observed['mouth_entry']['lives']==observed['campaign_setup']['lives'],observed['mouth_entry']
    assert observed['mouth_open']==0x30,observed['mouth_open']
    bonus=observed['bonus']
    if not(args.race and args.progress==4):
        assert bonus['progressing'] and bonus['finisher']==args.progress and bonus['failures']==0,bonus
        assert all(v>0 for v in bytes.fromhex(observed['wrong_input']['hex'])),observed['wrong_input']
        assert bytes.fromhex(observed['owner_input']['hex'])==b'\0\0\0',observed['owner_input']
    advanced=observed['next_stage']
    assert advanced['failures']==0 and not advanced['progressing'] and len(advanced['actors'])==4,advanced
    target=9 if args.race and args.progress==4 else 1
    assert all(a['level']==target and not a['fallen'] for a in advanced['actors']),advanced
    assert [a['character'] for a in advanced['actors']]==[a['character'] for a in before],advanced
    if args.race:
        assert observed['race_setup']['remaining']>0
        result=observed['race_outcome'];warper=observed['race_setup']['warper']
        assert result['finisher']==2 and observed['boss_exit_mode']==3,result
        assert result['actors'][warper-1]['state']==0 and result['actors'][warper-1]['transition']==2,result
        assert result['steps']-observed['race_setup']['world']['steps']==observed['race_setup']['remaining'],observed['race_setup']
        print('PASS: simultaneous native warp and stage-exit requests choose the lower player number',flush=True)
    if target==1:
        print('PASS: actual native hawkmouth advances the whole party, retained roster and fallen seat',flush=True)
        print('PASS: native bonus ignores another seat and accepts the finisher for all three reels',flush=True)
if args.warp:
    assert observed['warp_setup']['actors'][warp_fallen-1]['fallen'],observed['warp_setup']
    assert observed['warp_card']['progressing'] and observed['warp_card']['failures']==0,observed['warp_card']
    advanced=observed['after_warp']
    assert advanced['failures']==0 and not advanced['progressing'] and len(advanced['actors'])==4,advanced
    assert all(a['level']==9 and not a['fallen'] for a in advanced['actors']),advanced
    assert advanced['lives']==observed['warp_setup']['lives'] and advanced['coins']==1,advanced
    assert [a['character'] for a in advanced['actors']]==[a['character'] for a in before],advanced
    print('PASS: native warp-jar handler advances all four to world 4 with team stock, coins and roster retained',flush=True)
if args.contacts:print('PASS: one native enemy damages all four nearby players, with one AI update per simulation step',flush=True)
if args.heart:
    assert 'heart_collected' in observed,'The native heart must be created and collected'
    print('PASS: forced eighth defeat produces a native heart; only its actual collector heals, with no shared capacity change',flush=True)
if args.friendly_bomb:
    assert 'bomb_result' in observed,'The native bomb did not complete its explosion fixture'
    print('PASS: native bomb expires while held without friendly damage or invulnerability' if args.held_bomb else 'PASS: native player-thrown bomb explodes against all four without friendly damage or invulnerability',flush=True)
    assert 'spike_result' in observed,'The original spike collision handler must run'
    print('PASS: original spike terrain still damages only the exposed player',flush=True)
if args.pool and not args.contacts:
    assert observed['during_p1_door']['actors'][1]['x']>observed['separated']['actors'][1]['x']
    nodes=observed['objects_before']['objects']
    assert len(nodes)>9,nodes
    assert any(o['slot']>=9 and o['sprites']>0 for o in nodes),nodes
    for key in ('objects_before','objects_after','overlap'):
        authored=[o['source'] for o in observed[key]['objects'] if o['source']<128]
        assert len(authored)==len(set(authored)),(key,authored)
    step_delta=observed['pool_after']['steps']-observed['pool_before']['steps']
    later={o['slot']:o for o in observed['objects_after']['objects']}
    advanced=0
    for o in nodes:
        if o['slot'] in later and later[o['slot']]['source']==o['source']:
            delta=later[o['slot']]['updates']-o['updates']
            assert 0<=delta<=step_delta+1,(step_delta,o,later[o['slot']])
            advanced+=delta>0
    assert advanced>=4,(advanced,nodes)
    assert observed['pool_after']['failures']==0,observed['pool_after']
    print('PASS: more than nine shared native objects, distant-view art, once-per-step updates and unduplicated overlap',flush=True)
