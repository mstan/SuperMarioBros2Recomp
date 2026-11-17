from pathlib import Path
import json
import os
import socket
import subprocess
import argparse
import time
import struct
from smb2_coop_probe import mod_record

root=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description='Finite native co-op actor and original-door room regression through the game TCP interface.')
parser.add_argument('--exe',type=Path,required=True)
parser.add_argument('--rom',type=Path,required=True)
parser.add_argument('--out',type=Path,required=True)
parser.add_argument('--rooms',action='store_true')
parser.add_argument('--pickup',action='store_true',help='Pull original grass in P2 room before P1 arrives; implies --rooms')
parser.add_argument('--deaths',action='store_true',help='Force native dying states and check individual waiting and one-life team retry')
parser.add_argument('--first-fallen',type=int,choices=(1,2,3,4),default=2)
parser.add_argument('--interp-only',action='store_true')
parser.add_argument('--widescreen',choices=('fit','16:9','21:9','32:9'))
args=parser.parse_args()
rooms_mode=args.rooms or args.pickup
assert not (rooms_mode and args.deaths),'Use separate room and death scenarios'
out=args.out.resolve()
out.mkdir(parents=True,exist_ok=False)
exe=args.exe.resolve()
rom=args.rom.resolve()
timeline=out/'movement.input'
timeline.write_text('0 -\n180 START\n182 -\n300 A\n302 -\n380 2:A\n382 2:-\n460 3:A\n462 3:-\n540 4:A\n542 4:-\n'+
    '1190 2:-\n1190 3:-\n1190 4:-\n'
    '1350 2:RIGHT\n1358 2:-\n1370 3:A\n1378 3:-\n'+
    ('1460 2:UP\n1468 2:-\n'+('1570 2:B\n1578 2:-\n1740 UP\n1748 -\n' if args.pickup else '1600 UP\n1608 -\n') if rooms_mode else ''))
(out/'config.ini').write_text('[Audio]\nEnabled=1\nVolume=0\n[Video]\nFullscreen=0\n')
with socket.socket() as reserve:
    reserve.bind(('127.0.0.1',0))
    port=reserve.getsockname()[1]
log=(out/'run.log').open('w')
p=subprocess.Popen([str(exe),str(rom),'--coop-players','4','--hidden','--no-save',
    '--config',str(out/'config.ini'),'--window-input',str(timeline),'--exit-after','2400' if args.deaths else '2200' if args.pickup else '1900' if rooms_mode else '1500',
    '--uncapped','--tcp',str(port)]+(['--interp-only'] if args.interp_only else [])+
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
stream=sock.makefile('rwb',buffering=0)
seq=0
def request(cmd,**kw):
    global seq
    seq+=1
    stream.write((json.dumps(dict(id=seq,cmd=cmd,**kw))+'\n').encode())
    reply=json.loads(stream.readline())
    assert reply.get('ok'),reply
    return reply
observed={}
while p.poll() is None:
    state=request('state')
    frame=state['frame']
    if frame>=1300 and 'before' not in observed:
        observed['before']=request('smb2_coop_world')
    if frame>=1360 and 'move' not in observed:
        observed['move']=request('smb2_coop_world')
    if frame>=1390 and 'jump' not in observed:
        observed['jump']=request('smb2_coop_world')
        request('screenshot',layer='picture',path=str(out/'split.png'))
        assert struct.unpack('>II',(out/'split.png').read_bytes()[16:24])==(640,480)
        if args.widescreen:observed['widescreen']=request('smb2_ws_state')
        request('save_state',path=str(out/'world.cycstate'))
        if not rooms_mode and not args.deaths: break
        if args.deaths:
            observed['lives_before']=int(request('read_ram',addr=0x4ed,len=1)['hex'],16)
            request('smb2_coop_actor',player=args.first_fallen,y=observed['jump']['actors'][args.first_fallen-1]['y']+512,state=7)
        else:
            terrain=bytes.fromhex(request('read_ram',addr=0x6000,len=2400)['hex'])
            doors=[i for i,t in enumerate(terrain) if t in (0x51,0x52,0x83)]
            assert doors, 'No original door in intro room'
            observed['doors']=doors
            offset=doors[-1]
            dx=(offset%16)*16;dy=(offset//240)*240+((offset%240)//16)*16-16
            observed['door_position']=[dx,dy]
            request('smb2_coop_actor',player=2,x=dx,y=dy,invulnerability=255)
    if args.deaths and frame>=1480 and 'individual_death' not in observed:
        observed['individual_death']=request('smb2_coop_world')
        observed['lives_individual']=int(request('read_ram',addr=0x4ed,len=1)['hex'],16)
        request('save_state',path=str(out/'individual-death.cycstate'))
        for actor in observed['individual_death']['actors']:
            if actor['seat']!=args.first_fallen:request('smb2_coop_actor',player=actor['seat'],y=actor['y']+512,state=7)
    if args.deaths and frame>=2150:
        observed['retry']=request('smb2_coop_world')
        observed['lives_retry']=int(request('read_ram',addr=0x4ed,len=1)['hex'],16)
        request('screenshot',layer='picture',path=str(out/'retry.png'))
        break
    if rooms_mode and frame>=1520 and 'separated' not in observed:
        observed['separated']=request('smb2_coop_world')
        request('screenshot',layer='picture',path=str(out/'separated.png'))
        request('smb2_coop_actor',player=1,x=dx,y=dy,invulnerability=255)
        if args.pickup:
            remote=observed['separated']['actors'][1]['room']
            grass_map=bytes.fromhex(request('smb2_coop_room',room=remote,addr=0x6000,len=2400)['hex'])
            grass=next(i for i,t in enumerate(grass_map) if t==0x44)
            gx=(grass//240)*256+(grass%16)*16
            gy=((grass%240)//16)*16-16
            observed['grass']={'room':remote,'index':grass,'original':grass_map[grass],'x':gx,'y':gy}
            request('smb2_coop_actor',player=2,x=gx,y=gy,invulnerability=255)
    if args.pickup and frame>=1620 and 'pulled' not in observed:
        observed['pulled']=request('smb2_coop_world')
        observed['grass']['pulled']=bytes.fromhex(request('smb2_coop_room',room=remote,addr=0x6000+grass,len=1)['hex'])[0]
        request('screenshot',layer='picture',path=str(out/'pulled.png'))
    if rooms_mode and frame>=1462 and 'door_input' not in observed:
        observed['door_input']=request('smb2_coop_world')
    if rooms_mode and frame>=(1980 if args.pickup else 1780):
        observed['reunited']=request('smb2_coop_world')
        request('screenshot',layer='picture',path=str(out/'reunited.png'))
        request('save_state',path=str(out/'rooms.cycstate'))
        if args.pickup:
            observed['grass']['after_reunion']=bytes.fromhex(request('smb2_coop_room',room=remote,addr=0x6000+grass,len=1)['hex'])[0]
            item_ram=bytes.fromhex(request('smb2_coop_room',room=remote,addr=0,len=2048)['hex'])
            carrier=observed['reunited']['actors'][1]
            slot=carrier['carried']
            observed['carried']={'seat':2,'holding':carrier['holding'],'slot':slot,
                'x':item_ram[0x15+slot]*256+item_ram[0x29+slot],
                'y':item_ram[0x1f+slot]*256+item_ram[0x33+slot],
                'timer':item_ram[0xa8+slot]}
        break
if rooms_mode or args.deaths:
    request('menu',**{'open':True})
    before_restore=request('smb2_coop_world')
    request('save_state',path=str(out/'rooms-paused.cycstate'))
    request('smb2_coop_actor',player=2,x=400)
    assert request('smb2_coop_world')['actors'][1]['x']==400
    request('load_state',path=str(out/'rooms-paused.cycstate'))
    restored=request('smb2_coop_world')
    assert {k:v for k,v in restored.items() if k!='id'}=={k:v for k,v in before_restore.items() if k!='id'}
    request('save_state',path=str(out/'rooms-restored.cycstate'))
    original_record=mod_record((out/'rooms-paused.cycstate').read_bytes(),b'super-mario-bros-2.coop.world')[1]
    restored_record=mod_record((out/'rooms-restored.cycstate').read_bytes(),b'super-mario-bros-2.coop.world')[1]
    assert original_record==restored_record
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
if rooms_mode:
    sep=observed['separated']['actors'];joined=observed['reunited']['actors']
    assert observed['separated']['failures']==0 and observed['reunited']['failures']==0
    assert sep[0]['room']!=sep[1]['room'] and sep[0]['area']!=sep[1]['area']
    assert sep[0]['room']==sep[2]['room']==sep[3]['room']
    assert joined[0]['room']==joined[1]['room'] and joined[0]['room']!=joined[2]['room']
    print('PASS: P2 original-door transition, independently live rooms, and P1 native-door reunion',flush=True)
    if args.pickup:
        assert observed['grass']['pulled']!=observed['grass']['original'],observed['grass']
        assert observed['grass']['after_reunion']==observed['grass']['pulled'],observed['grass']
        assert observed['carried']['holding'] and observed['carried']['timer'],observed['carried']
        assert observed['carried']['x']==joined[1]['x'],(observed['carried'],joined[1])
        assert joined[0]['x']!=joined[1]['x']
        print('PASS: native B-button grass pickup stays consumed after another player joins',flush=True)
        print('PASS: original carried object follows P2 after P1 joins the room',flush=True)
if args.deaths:
    fallen=observed['individual_death']['actors'];retry=observed['retry']['actors']
    assert observed['individual_death']['failures']==0 and observed['retry']['failures']==0
    assert [a['fallen'] for a in fallen]==[p==args.first_fallen for p in (1,2,3,4)],fallen
    assert observed['lives_individual']==observed['lives_before']
    assert observed['lives_retry']==observed['lives_before']-1,observed
    assert all(not a['fallen'] for a in retry),retry
    assert [a['character'] for a in retry]==[a['character'] for a in before]
    print('PASS: native individual death waits without stock loss; full team wipe spends one life and retries all four with the same roster',flush=True)
