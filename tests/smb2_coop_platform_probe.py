"""Original carpet controls, platform lifetime and independent rocket travel.

Uses finite guest-frame workloads, real SDL action rows and isolated profiles.
Enemy stun and positions are forced; pickup, riding, jump, handoff and expiry
must execute their original handlers. No desktop automation or elapsed kills.
"""
import argparse,atexit,json,os,re,shutil,socket,subprocess,time,hashlib
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SYMBOLS={k:int(v,16) for k,v in re.findall(r'#define SMB2_(\w+) (0x[0-9A-F]+)',(ROOT/'smb2_symbols.h').read_text())}
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('--exe',type=Path,required=True)
ap.add_argument('--rom',type=Path,required=True)
ap.add_argument('--out',type=Path,required=True)
ap.add_argument('--rocket',action='store_true',help='Use the authored4-2 rocket and native passenger drop instead of the carpet')
ap.add_argument('--rocket-cached',action='store_true',help='With --rocket: preserve an existing actor in the occupied destination room')
args=ap.parse_args()
if args.rocket_cached and not args.rocket:ap.error('--rocket-cached requires --rocket')
exe=args.exe.resolve();out=args.out.resolve();out.mkdir(parents=True,exist_ok=False)
shutil.copytree(exe.parent/'mods/packages',out/'mods/packages')
(out/'config.ini').write_text('[Audio]\nEnabled=1\nVolume=0\n[Video]\nFullscreen=0\n')
with socket.socket() as reserve:reserve.bind(('127.0.0.1',0));port=reserve.getsockname()[1]
env={k:v for k,v in os.environ.items() if not k.startswith(('NES_NET_','NES_RB_','RNET_SIM_','RNET_RB_'))}
env.update(NESRECOMP_NO_LAUNCHER='1',SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy',NESRECOMP_REPLAY_DIR=str(out/'diagnostics'))
log=(out/'run.log').open('w')
p=subprocess.Popen([str(exe),str(args.rom.resolve()),'--coop-players','4','--hidden','--no-save','--config',str(out/'config.ini'),
 '--mods-root',str(out/'mods'),'--tcp',str(port),'--exit-after','24000'],cwd=out,env=env,stdout=log,stderr=subprocess.STDOUT,
 creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
print('test-owned campaign PID',p.pid,flush=True)
while True:
 if p.poll() is not None:raise RuntimeError((out/'run.log').read_text())
 try:s=socket.create_connection(('127.0.0.1',port),timeout=.5);break
 except (ConnectionRefusedError,socket.timeout):time.sleep(.01)
s.settimeout(None);stream=s.makefile('rwb',buffering=0);seq=0;observed={}
def cmd(command,**kw):
 global seq
 seq+=1;stream.write((json.dumps(dict(id=seq,cmd=command,**kw))+'\n').encode())
 raw=stream.readline()
 if not raw:raise RuntimeError('Owned game closed TCP')
 r=json.loads(raw);assert r.get('ok'),r;return r
def close():
 (out/'observed.json').write_text(json.dumps(observed,indent=2))
 if p.poll() is None:
  try:cmd('quit')
  except (OSError,RuntimeError,ValueError,AssertionError) as e:print('Owned game quit failed',p.pid,e,flush=True);return
 p.wait();log.close()
atexit.register(close)
def frame():return cmd('state')['frame']
def advance(n):
 target=frame()+n
 while frame()<target:time.sleep(.001)
def world():
 w=cmd('smb2_coop_world');assert not w['failures'],w;return w
def objects(room):return cmd('smb2_coop_objects',room=room)['objects']
def save(name):cmd('save_state',path=str(out/(name+'.cycstate')))
def wait_for(predicate,frames,label):
 end=frame()+frames
 while True:
  value=predicate()
  if value:return value
  if frame()>=end:
   w=world();observed['failed_gate']={'label':label,'world':w,'objects':{a['room']:objects(a['room']) for a in w['actors']}}
   save('failed-gate')
   raise AssertionError(('Finite guest-frame scenario exhausted',label,w))
  time.sleep(.001)
def hold(player,name,frames=8):cmd('action',player=player,name=name,frames=frames)
def room_byte(room,addr):return int(cmd('smb2_coop_room',room=room,addr=addr,len=1)['hex'],16)
def rocket_case():
 advance(180);hold(1,'start',4);advance(120)
 for addr,val in ((0x4e7,10),(0x531,10),(0x635,3)):cmd('write_ram',addr=addr,val=val)
 for player in range(1,5):hold(player,'a',4);advance(80)
 wait_for(lambda:world()['ready'],1800,'native stage4-2 entry')
 for player in range(1,5):cmd('smb2_coop_actor',player=player,invulnerability=255)
 table=(ROOT/'disasm/smb2/src/levels/level-data-pointers.asm').read_text().split('LevelDataPointersHi:')[0]
 group=re.search(r'; Level 4-2\s*\n(.*?)(?=\s*; Level|\Z)',table,re.S)[1]
 areas=re.findall(r'\.db <(LevelData_\w+)',group)
 found=[]
 for area,label in enumerate(areas):
  if label!=f'LevelData_4_2_Area{area}':continue
  cmd('smb2_coop_actor',player=2,area=area,x=120,y=96,invulnerability=255)
  room=world()['actors'][1]['room'];pages=room_byte(room,SYMBOLS['CurrentLevelPages'])+1
  terrain=bytes.fromhex(cmd('smb2_coop_room',room=room,addr=0x6000,len=pages*240)['hex'])
  for offset,tile in enumerate(terrain):
   if tile==0x46:found.append((area,room,offset))
  if found:break
 assert len(found)==1,found
 area,room,offset=found[0];x=offset//240*256+offset%16*16;y=offset%240//16*16
 observed['authored_rocket']={'stage':10,'area':area,'room':room,'offset':offset,'x':x,'y':y}
 observed['forced']={'stage_and_room_setup':True,'positions':True,'invulnerability':True,'rocket_or_drop_result':False}
 if args.rocket_cached:
  # The original spawn handler deliberately skips enemies within 24 pixels
  # of the player. Approach the authored Autobomb instead of overlapping it.
  cmd('smb2_coop_actor',player=3,area=3,x=384,y=80,invulnerability=255)
  cached_room=world()['actors'][2]['room']
  existing=wait_for(lambda:next((o for o in objects(cached_room) if o['type']==0x26 and o['state']==1),None),180,'authored destination Autobomb activation')
  cmd('menu',**{'open':True})
  existing=next(o for o in objects(cached_room) if o['slot']==existing['slot'])
  observed['cached_target_before']={'room':cached_room,'object':existing}
  cmd('menu',**{'open':False})
 cmd('menu',**{'open':True});cmd('smb2_coop_actor',player=2,x=x,y=y-16,state=0,invulnerability=255)
 save('rocket-pickup-pending');cmd('menu',**{'open':False});advance(8);hold(2,'b',8)
 rocket=wait_for(lambda:next((o for o in objects(room) if o['type']==0x38 and o['state']==1),None),180,'native rocket grass pickup')
 observed['rocket_pulled']={'world':world(),'rocket':rocket};save('rocket-launch-pending')
 wait_for(lambda:world()['actors'][1]['room']!=room,700,'native independent rocket area transition')
 observed['arrival']=world();assert not observed['arrival']['progressing'],observed['arrival']
 assert all(observed['arrival']['actors'][p]['area']==0 for p in (0,3)),observed['arrival']
 assert observed['arrival']['actors'][2]['area']==(3 if args.rocket_cached else 0),observed['arrival']
 if args.rocket_cached:
  previous=observed['cached_target_before'];assert observed['arrival']['actors'][1]['room']==previous['room']
  retained=next(o for o in objects(previous['room']) if o['slot']==previous['object']['slot'])
  assert all(retained[k]==previous['object'][k] for k in ('slot','type','state','source')),(previous,retained)
  assert retained['updates']>previous['object']['updates'],(previous,retained)
  observed['cached_target_after']=retained
 save('rocket-arrival');cmd('screenshot',layer='picture',path=str(out/'rocket-arrival.png'))
 destination=observed['arrival']['actors'][1]['room']
 assert sum(o['type']==0x38 and o['state']==1 for r in range(observed['arrival']['rooms']) for o in objects(r))==1,'A transferred rocket must remain unique'
 assert observed['arrival']['actors'][1]['rocket'] and not observed['arrival']['actors'][1]['holding'],observed['arrival']
 vehicle=wait_for(lambda:next((o for o in objects(destination) if o['type']==0x38 and o['state']==1 and 48<=o['y']<80),None),300,'native rocket arrival approach')
 cmd('menu',**{'open':True})
 vehicle=next(o for o in objects(destination) if o['slot']==vehicle['slot'])
 assert vehicle['y']>=48,vehicle
 cmd('smb2_coop_actor',player=3,area=observed['arrival']['actors'][1]['area'],x=vehicle['x'],y=vehicle['y']-16,state=0,invulnerability=255)
 observed['nearby_nonpassenger']={'world':world(),'rocket':vehicle}
 save('rocket-drop-pending');cmd('menu',**{'open':False})
 wait_for(lambda:not world()['actors'][1]['rocket'],120,'native rocket passenger dropoff')
 observed['dropped']=world();assert observed['dropped']['actors'][1]['room']==destination,observed['dropped']
 assert not observed['dropped']['actors'][2]['rocket'],observed['dropped']
 assert not observed['dropped']['progressing'] and all(observed['dropped']['actors'][p]['area']==0 for p in (0,3)),observed['dropped']
 advance(100);observed['after_drop']={'world':world(),'objects':objects(destination)}
 assert not any(o['type']==0x38 and o['state']==1 for o in observed['after_drop']['objects']),observed['after_drop']
 assert room_byte(room,0x6000+offset)!=0x46,'The original rocket grass must stay consumed'
 (out/'passed.json').write_text(json.dumps({'passed':True,'cached_destination':args.rocket_cached,'forced':observed['forced'],'binary_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),'scope':'authored native grass pickup, original rocket launch, independent area transition, passenger release and native departure'},indent=2))
 print('PASS native authored rocket pickup, independent flight and passenger dropoff',flush=True)

if args.rocket:
 rocket_case();close();atexit.unregister(close);raise SystemExit(0)

# The first carpet is created by lifting this actual authored Pidgit.
source=ROOT/'disasm/smb2/src/levels/1/1-2/1-2-area0-enemies.asm'
page=0
for line in source.read_text().splitlines():
 m=re.search(r'; Page ([0-9A-F]+)',line)
 if m:page=int(m[1],16)
 m=re.search(r'enemy \$([0-9A-F]+), \$([0-9A-F]+), Enemy_Pidgit',line)
 if m:
  pidgit_x=page*256+int(m[1],16)*16;pidgit_y=int(m[2],16)*16;break
else:raise AssertionError('Missing authored Pidgit placement')
observed['authored_pidgit']={'stage':1,'area':0,'x':pidgit_x,'y':pidgit_y}
observed['forced']={'position':True,'invulnerability':True,'pidgit_native_stun':255,'pickup_or_platform_result':False}
advance(180);hold(1,'start',4);advance(120)
for addr,val in ((0x4e7,1),(0x531,1),(0x635,0)):cmd('write_ram',addr=addr,val=val)
for player in range(1,5):hold(player,'a',4);advance(80)
wait_for(lambda:world()['ready'],1800,'native campaign entry')
for player in (1,3,4):cmd('smb2_coop_actor',player=player,x=120,y=176,invulnerability=255)
cmd('smb2_coop_actor',player=2,x=pidgit_x,y=pidgit_y-32,invulnerability=255)
room=world()['actors'][1]['room']
bird=wait_for(lambda:next((o for o in objects(room) if o['type']==0x12 and o['state']==1),None),180,'authored Pidgit activation')
observed['pidgit_before']=bird
cmd('menu',**{'open':True})
bird=next(o for o in objects(room) if o['slot']==bird['slot'])
observed['pidgit_frozen']=bird
cmd('smb2_coop_object',room=room,slot=bird['slot'],stun=255,x=pidgit_x,y=pidgit_y)
bird=next(o for o in objects(room) if o['slot']==bird['slot'])
cmd('smb2_coop_actor',player=2,x=bird['x'],y=bird['y']-32,state=0,invulnerability=255)
save('pidgit-pickup-pending');cmd('menu',**{'open':False})
advance(16);observed['standing_on_pidgit']=world();hold(2,'b',8)
carpet=wait_for(lambda:next((o for o in objects(room) if o['type']==0x41 and o['state']==1),None),120,'native Pidgit pickup creates carpet')
observed['carpet_created']={'world':world(),'carpet':carpet}
advance(16)
if world()['actors'][1]['holding']:hold(2,'b',8)
advance(12)
observed['riding_before']=world();hold(2,'right',40);advance(24)
observed['riding_after']=world()
assert observed['riding_after']['actors'][1]['x']>observed['riding_before']['actors'][1]['x']+8,(observed['riding_before'],observed['riding_after'])
carpet=next(o for o in objects(room) if o['type']==0x41 and o['state']==1)
cmd('menu',**{'open':True})
carpet=next(o for o in objects(room) if o['type']==0x41 and o['state']==1)
cmd('smb2_coop_actor',player=3,x=carpet['x'],y=carpet['y']+12,state=0,invulnerability=255)
observed['nearby_setup']={'world':world(),'carpet':carpet};save('nearby-nonrider-pending')
cmd('menu',**{'open':False});advance(4)
hold(2,'right',80);hold(3,'left',80);advance(20)
observed['nearby_after']={'world':world(),'objects':objects(room)}
after=observed['nearby_after']['world'];before=observed['nearby_setup']['world']
carpet=next(o for o in observed['nearby_after']['objects'] if o['type']==0x41 and o['state']==1)
assert carpet['rider']==2,carpet
assert after['actors'][2]['y']>=before['actors'][2]['y']-2,(before,after)
assert after['actors'][1]['x']>before['actors'][1]['x']+8,(before,after)
cmd('screenshot',layer='picture',path=str(out/'carpet-nearby.png'))
save('nearby-after')
hold(2,'right',1);hold(3,'left',1)
cmd('smb2_coop_actor',player=3,x=120,y=176,state=0,invulnerability=255)
cmd('smb2_coop_actor',player=2,invulnerability=255)
hold(2,'a',30)
carpet=wait_for(lambda:next((o for o in objects(room) if o['type']==0x41 and o['state']==1 and not o['rider']),None),60,'native rider jump release')
observed['rider_jumped']={'world':world(),'carpet':carpet};assert not carpet['rider'],observed['rider_jumped']
cmd('menu',**{'open':True})
carpet=next(o for o in objects(room) if o['type']==0x41 and o['state']==1)
cmd('smb2_coop_actor',player=3,x=carpet['x']+8,y=carpet['y']-32,state=0,invulnerability=255)
save('rider-handoff-pending');cmd('menu',**{'open':False});advance(16)
carpet=next(o for o in objects(room) if o['type']==0x41 and o['state']==1)
observed['new_rider']={'world':world(),'carpet':carpet};assert carpet['rider']==3,observed['new_rider']
hold(3,'right',60);advance(24)
observed['new_rider_moved']=world()
assert observed['new_rider_moved']['actors'][2]['x']>observed['new_rider']['world']['actors'][2]['x']+8,observed['new_rider_moved']
# The carpet's original lifetime, expiry and falling physics still run.
dying=wait_for(lambda:next((o for o in objects(room) if o['type']==0x41 and o['state']==1 and o['phase_mode']<=8),None),700,'native carpet lifetime')
cmd('menu',**{'open':True});save('carpet-expiry-pending');cmd('menu',**{'open':False})
wait_for(lambda:not any(o['slot']==dying['slot'] and o['state']==1 for o in objects(room)),80,'native carpet expiry')
advance(32);observed['expired']=world()
assert observed['expired']['actors'][2]['fallen'] or observed['expired']['actors'][2]['y']>dying['y']-18,observed['expired']
(out/'passed.json').write_text(json.dumps({'passed':True,'binary_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),'forced':observed['forced'],'scope':'native Pidgit pickup, P2 carpet control, nearby nonrider isolation, native jump release, P3 landing/control and native expiry'},indent=2))
print('PASS native carpet control, nonrider isolation, rider handoff and original expiry',flush=True)
