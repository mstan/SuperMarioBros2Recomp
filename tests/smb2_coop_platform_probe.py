"""Original terrain, platforms, climbing and independent room travel.

Uses finite guest-frame workloads, real SDL action rows and isolated profiles.
Enemy stun and positions are forced; pickup, riding, jump, handoff, contact,
cycles and expiry must execute their original handlers. No desktop automation
or elapsed kills.
"""
import argparse,atexit,json,os,re,shutil,socket,struct,subprocess,time,hashlib
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SYMBOLS={k:int(v,0) for k,v in re.findall(r'#define SMB2_(\w+) (0x[0-9A-F]+|[0-9]+)',(ROOT/'smb2_symbols.h').read_text())}
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('--exe',type=Path,required=True)
ap.add_argument('--rom',type=Path,required=True)
ap.add_argument('--out',type=Path,required=True)
ap.add_argument('--rocket',action='store_true',help='Use the authored4-2 rocket and native passenger drop instead of the carpet')
ap.add_argument('--rocket-cached',action='store_true',help='With --rocket: preserve an existing actor in the occupied destination room')
ap.add_argument('--falling-log',action='store_true',help='Use the authored5-1 log, two riders, underside contact and native cycle')
ap.add_argument('--whale',action='store_true',help='Use the authored4-2 whale spout, native riding, side damage and cycle')
ap.add_argument('--climb',action='store_true',help='Use authored1-1 vines for opposite controls and a native room round trip')
ap.add_argument('--quicksand',action='store_true',help='Use authored 2-1 quicksand for independent entry heights, sinking and jumping')
ap.add_argument('--quicksand-fast',action='store_true',help='Use authored 2-2 fast quicksand for independent sinking, jumping and native depth deaths')
ap.add_argument('--dig',action='store_true',help='Use authored 2-1 sand for native digging, shared collision edits and cached revisits')
ap.add_argument('--pow',action='store_true',help='Use an authored 1-1 POW block for native pickup, throw, room quake and enemy defeat')
ap.add_argument('--stopwatch',action='store_true',help='Pull the fifth original large vegetable and verify room-isolated native stopwatch freeze and expiry')
ap.add_argument('--star',action='store_true',help='Collect the native fifth-cherry star as a nonanchor and verify independent contact effects and original expiry')
ap.add_argument('--authored-stage',type=int,choices=range(20),help='Exercise native terrain/collision on every authored page of this campaign stage')
ap.add_argument('--authored-area',type=int,choices=range(10),action='append',help='With --authored-stage: target authored areas (repeatable)')
ap.add_argument('--ice',action='store_true',help='Use authored 4-1 ice for independent native acceleration and release friction')
ap.add_argument('--conveyors',action='store_true',help='Use authored 7-2 conveyor belts for simultaneous opposite native floor motion')
args=ap.parse_args()
if args.rocket_cached and not args.rocket:ap.error('--rocket-cached requires --rocket')
if args.authored_area is not None and args.authored_stage is None:ap.error('--authored-area requires --authored-stage')
if sum((args.rocket,args.falling_log,args.whale,args.climb,args.quicksand,args.quicksand_fast,args.dig,args.ice,args.conveyors,args.pow,args.stopwatch,args.star,args.authored_stage is not None))>1:ap.error('Select one platform mechanic per run')
exe=args.exe.resolve();out=args.out.resolve();out.mkdir(parents=True,exist_ok=False)
shutil.copytree(exe.parent/'mods/packages',out/'mods/packages')
(out/'config.ini').write_text('[Audio]\nEnabled=1\nVolume=0\n[Video]\nFullscreen=0\n')
with socket.socket() as reserve:reserve.bind(('127.0.0.1',0));port=reserve.getsockname()[1]
env={k:v for k,v in os.environ.items() if not k.startswith(('NES_NET_','NES_RB_','RNET_SIM_','RNET_RB_'))}
env.update(NESRECOMP_NO_LAUNCHER='1',SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy',NESRECOMP_REPLAY_DIR=str(out/'diagnostics'))
log=(out/'run.log').open('w')
p=subprocess.Popen([str(exe),str(args.rom.resolve()),'--coop-players','4','--coop-view','split','--hidden','--no-save','--config',str(out/'config.ini'),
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
def authored_rooms_case():
 stage=args.authored_stage
 payload=args.rom.read_bytes()[16:]
 def original(name,offset=0):return payload[SYMBOLS[name+'_BANK']*0x4000+((SYMBOLS[name]+offset)&0x3fff)]
 advance(180);hold(1,'start',4);advance(120)
 for addr,val in ((0x4e7,stage),(0x531,stage),(0x635,stage//3)):cmd('write_ram',addr=addr,val=val)
 for player in range(1,5):hold(player,'a',4);advance(80)
 wait_for(lambda:world()['ready'],1800,'native stage entry');cmd('menu',**{'open':True})
 table=(ROOT/'disasm/smb2/src/levels/level-data-pointers.asm').read_text().split('LevelDataPointersHi:')[0]
 level,group=re.findall(r'; Level (\d-\d)\s*\n(.*?)(?=\s*; Level|\Z)',table,re.S)[stage]
 wn,sn=level.split('-');observed['stage']=stage;observed['areas']={}
 solid_top=lambda t:t>=(0x12,0x60,0x91,0xca)[t>>6]
 solid_body=lambda t:t>=(0x18,0x69,0x98,0xd5)[t>>6]
 for area,label in enumerate(re.findall(r'\.db <(LevelData_\w+)',group)):
  if label!=f'LevelData_{wn}_{sn}_Area{area}' or (args.authored_area is not None and area not in args.authored_area):continue
  source=ROOT/'disasm/smb2/src/levels'/wn/level/f'{level}-area{area}.asm'
  if 'levelHeader ' not in source.read_text():
   observed['areas'][area]={'excluded':'no authored levelHeader'};continue
  for player in range(1,5):cmd('smb2_coop_actor',player=player,invulnerability=255,health=31)
  for player in (2,3):cmd('smb2_coop_actor',player=player,area=area,x=120,y=80,state=0,invulnerability=255)
  room=world()['actors'][1]['room'];pages=room_byte(room,SYMBOLS['CurrentLevelPages'])+1
  horizontal=room_byte(room,SYMBOLS['IsHorizontalLevel'])
  index=original('LevelAreaStartIndexes',stage)+area
  pointer=original('LevelDataPointersLo',index)|(original('LevelDataPointersHi',index)<<8)
  at=SYMBOLS['LevelDataPointersLo_BANK']*0x4000+(pointer&0x3fff);header=payload[at:at+4]
  assert pages==1+(header[2]>>4) and horizontal==header[0]>>7,('Native cached room must match its original header',stage,area,pages,horizontal,header.hex())
  terrain=bytes.fromhex(cmd('smb2_coop_room',room=room,addr=0x6000,len=pages*240)['hex'])
  detail={'room':room,'horizontal':horizontal,'pages':[]};observed['areas'][area]=detail
  for page in range(pages):
   def xy(i):return ((i//240*256 if horizontal else 0)+i%16*16,(0 if horizontal else i//240*240)+i%240//16*16)
   def clear(i):return i>=0 and not solid_body(terrain[i])
   if all(solid_body(t) for t in terrain[page*240:(page+1)*240]):
    detail['pages'].append({'page':page,'state':'sealed solid padding','tiles':terrain[page*240:(page+1)*240].hex()});continue
   # Activate this page before choosing collision-test positions. The native
   # spawner avoids an enemy directly beside a character, so use two distinct
   # vantage points before returning to the actual floor/shaft setup.
   for px0,px1,py0,py1 in ((64,192,64,160),(32,224,32,192)):
    for player,px,py in ((2,px0,py0),(3,px1,py1)):
     cmd('smb2_coop_actor',player=player,x=(page*256 if horizontal else 0)+px,
      y=(0 if horizontal else page*240)+py,state=0,invulnerability=255)
    cmd('menu',**{'open':False});advance(4);cmd('menu',**{'open':True})
   obstacles=[o for o in objects(room) if o['state']==1]
   def clear_for_player(px,floor_y):
    return not any(abs(o['x']-px)<64 and abs(o['y']-(floor_y-16))<64 for o in obstacles)
   candidates=[]
   for width in (8,6,4,2,1):
    for i in range(page*240,(page+1)*240):
     if i%16+width>16 or xy(i)[1]<32:continue
     if horizontal and i%240<32:continue
     if all(solid_top(terrain[j]) and terrain[j]!=0x1a and clear(j-16) and clear(j-32) for j in range(i,i+width)):
      px,py=xy(i)
      if clear_for_player(px+(16 if width>=4 else 0),py) and clear_for_player(px+max(0,width-2)*16,py):candidates.append((i,width))
    if candidates:break
   for player in range(1,5):cmd('smb2_coop_actor',player=player,invulnerability=255)
   if not candidates:
    if all(solid_body(t) for t in terrain[page*240:(page+1)*240]):
     detail['pages'].append({'page':page,'state':'sealed solid padding','tiles':terrain[page*240:(page+1)*240].hex()});continue
    # Empty shafts are traversable by falling, not by inventing a ground tile.
    cells=[i for i in range(page*240,(page+1)*240-32) if (not horizontal or i%240<192) and all(clear(i+d) for d in (0,16,32)) and not solid_top(terrain[i+32]) and clear_for_player(xy(i)[0],xy(i)[1]+32)]
    if not cells:
     detail['pages'].append({'page':page,'state':'unverified traversable geometry','tiles':terrain[page*240:(page+1)*240].hex()});raise AssertionError((area,page,'No safe native setup; retain this page as unverified'))
    i=cells[len(cells)//2];x,y=xy(i)
    for player,dx in ((2,0),(3,0)):cmd('smb2_coop_actor',player=player,x=x+dx,y=y,state=0,invulnerability=255)
    before=world();cmd('menu',**{'open':False});advance(8);cmd('menu',**{'open':True});after=world()
    assert all(after['actors'][p]['y']>before['actors'][p]['y'] for p in (1,2)),(area,page,before,after)
    detail['pages'].append({'page':page,'state':'native fall','before':before,'after':after})
    continue
   i,width=candidates[0];x,y=xy(i)
   positions=(x+16 if width>=4 else x,x+max(0,width-2)*16)
   for player,px in zip((2,3),positions):cmd('smb2_coop_actor',player=player,x=px,y=y-32,state=0,invulnerability=255)
   observed['active_page']={'area':area,'page':page,'floor_offset':i,'width':width,'nearby_tiles':terrain[max(0,i-80):i+16].hex()}
   save('page-setup')
   cmd('menu',**{'open':False});advance(8);cmd('menu',**{'open':True});before=world()
   record={'page':page,'state':'native landing','floor_offset':i,'width':width,'before':before};detail['pages'].append(record)
   assert all(before['actors'][p]['collision']&4 and before['actors'][p]['y']==y-32 for p in (1,2)),(area,page,record)
   if width>=6:
    cmd('menu',**{'open':False});advance(4);hold(2,'right',24);hold(3,'left',24)
    def moving_now():
     w=world();return w if w['links'][1]['vx']>0 and w['links'][2]['vx']<0 else None
    moved=wait_for(moving_now,40,'independent native horizontal controls');cmd('menu',**{'open':True})
    record['moved']=moved
    # Belts can cancel displacement while the original input still accelerates
    # each character. Check their independent native signed velocities.
    assert moved['links'][1]['vx']>0 and moved['links'][2]['vx']<0,(area,page,record)
    hold(2,'right',1);hold(3,'left',1)
   # Choose the already verified safe floor and let native gravity settle again.
   for player,px in zip((2,3),positions):cmd('smb2_coop_actor',player=player,x=px,y=y-32,state=0,invulnerability=255)
   cmd('menu',**{'open':False});advance(8);cmd('menu',**{'open':True})
   if width>=6 and y>=64 and (not horizontal or i%240>=64) and all(clear(j-d*16) for j in range(i,i+width) for d in range(1,5)):
    save('jump-pending');cmd('menu',**{'open':False});advance(4);hold(2,'a',24)
    def jumped_now():
     w=world();return w if w['actors'][1]['y']<y-36 else None
    record['jumped']=wait_for(jumped_now,40,'native jump before landing again')
    cmd('menu',**{'open':True});hold(2,'a',1)
   assert not world()['progressing'] and world()['lives']==3,(area,page,world())
   detail['objects']=objects(room)
  save(f'area-{area}');cmd('screenshot',layer='picture',path=str(out/f'area-{area}.png'))
  detail['state']='native page checks complete'
  print('Authored area',stage,area,'pages',pages,flush=True)
 assert observed['areas'],'The requested stage/area must name authored content, not a padded alias'
 (out/'passed.json').write_text(json.dumps({'passed':True,'stage':stage,'binary_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),
  'scope':'per-authored-page native landing/fall, independent movement and jumping where geometry allows; no exit, boss, pickup or unobserved encounter claim'},indent=2))

if args.authored_stage is not None:
 authored_rooms_case();close();atexit.unregister(close);raise SystemExit(0)

def surface_case():
 ice=args.ice;stage=9 if ice else 19
 advance(180);hold(1,'start',4);advance(120)
 for addr,val in ((0x4e7,stage),(0x531,stage),(0x635,stage//3)):cmd('write_ram',addr=addr,val=val)
 for player in range(1,5):hold(player,'a',4);advance(80)
 wait_for(lambda:world()['ready'],1800,'native surface stage entry')
 cmd('menu',**{'open':True})
 for player in range(1,5):cmd('smb2_coop_actor',player=player,invulnerability=255,health=31)
 table=(ROOT/'disasm/smb2/src/levels/level-data-pointers.asm').read_text().split('LevelDataPointersHi:')[0]
 level,group=re.findall(r'; Level (\d-\d)\s*\n(.*?)(?=\s*; Level|\Z)',table,re.S)[stage]
 world_name,stage_name=level.split('-');found={};tiles=(0x16,) if ice else (0x67,0x68)
 for area,label in enumerate(re.findall(r'\.db <(LevelData_\w+)',group)):
  if label!=f'LevelData_{world_name}_{stage_name}_Area{area}':continue
  cmd('smb2_coop_actor',player=2,area=area,x=120,y=80,state=0,invulnerability=255)
  room=world()['actors'][1]['room'];pages=room_byte(room,SYMBOLS['CurrentLevelPages'])+1
  horizontal=room_byte(room,SYMBOLS['IsHorizontalLevel'])
  terrain=bytes.fromhex(cmd('smb2_coop_room',room=room,addr=0x6000,len=pages*240)['hex'])
  for tile in tiles:
   if tile in found:continue
   for i,value in enumerate(terrain):
    if i%16>10 or value!=tile or terrain[i:i+6]!=bytes([tile])*6:continue
    x=(i//240*256 if horizontal else 0)+i%16*16
    y=(0 if horizontal else i//240*240)+i%240//16*16
    if y<48:continue
    found[tile]=dict(stage=stage,area=area,room=room,tile=tile,offset=i,x=x,y=y)
    break
  if len(found)==len(tiles):break
 observed['authored']=found;assert len(found)==len(tiles),found
 observed['forced']={'stage_rooms_positions_health_and_invulnerability':True,'terrain_motion_velocity_or_friction_result':False}
 for player,tile in zip((2,3),((0x16,0x16) if ice else tiles)):
  q=found[tile]
  cmd('smb2_coop_actor',player=player,area=q['area'],x=q['x']+32+(32 if player==3 and ice else 0),y=q['y']-32,state=0,invulnerability=255,health=31)
 if ice:cmd('smb2_coop_actor',player=4,area=1,x=120,y=96,state=0,invulnerability=255)
 cmd('menu',**{'open':False});advance(8);cmd('menu',**{'open':True})
 before=world();observed['settled']=before;save('surface-settled')
 assert all(before['actors'][p]['collision']&4 for p in (1,2)),before
 cmd('menu',**{'open':False})
 if ice:hold(2,'right',32);hold(3,'left',32)
 advance(24 if ice else 12);cmd('menu',**{'open':True})
 after=world();observed['moved']=after;save('surface-moved');a=after['actors'];b=before['actors']
 assert len({v['room'] for v in a})==2 and not after['progressing'],after
 assert all(not v['fallen'] for v in a) and after['lives']==before['lives'],after
 assert all(a[p]['x']==b[p]['x'] for p in (0,3)),(before,after)
 assert all(a[p]['y']==b[p]['y'] for p in (1,2)),(before,after)
 if ice:
  vx=[after['links'][p]['vx'] for p in (1,2)]
  assert 0<vx[0]<24 and -24<vx[1]<0 and a[1]['x']>b[1]['x'] and a[2]['x']<b[2]['x'],(before,after)
  # Fixed-frame neutral continuations avoid measuring TCP latency as friction.
  # The longer sample also compares complete room-audio state and PCM.
  for frames in (16,128):
   name=f'ice-release-{frames}'
   with (out/(name+'.log')).open('w') as f:
    result=subprocess.run([os.sys.executable,str(ROOT/'tests/smb2_coop_probe.py'),'--exe',str(exe),
     '--rom',str(args.rom.resolve()),'--out',str(out/name),'--coop-view','split','--continue-from',str(out/'surface-moved.cycstate'),
     '--frames-after',str(frames)]+(['--audio'] if frames==128 else []),cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT,
     creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
   assert result.returncode==0,(out/(name+'.log')).read_text()
   cmd('load_state',path=str(out/name/'native.cycstate'));released=world();observed[name]=released
   assert all(not released['actors'][p]['buttons'] and released['actors'][p]['y']==a[p]['y'] for p in (1,2)),released
   rv=[released['links'][p]['vx'] for p in (1,2)]
   if frames==16:assert 0<rv[0]<vx[0] and vx[1]<rv[1]<0,(vx,released)
   else:assert rv==[0,0],released
 else:
  steps=after['steps']-before['steps']
  assert a[1]['x']==b[1]['x']-steps and a[2]['x']==b[2]['x']+steps,(steps,b,a)
  assert all(not a[p]['buttons'] and not after['links'][p]['vx'] for p in (1,2)),after
 cmd('screenshot',layer='picture',path=str(out/'surface.png'))
 (out/'passed.json').write_text(json.dumps({'passed':True,'ice':ice,'forced':observed['forced'],
  'binary_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),
  'scope':'authored ice acceleration and native release friction with complete deterministic continuation' if ice else 'authored opposite conveyor motion once per world step with another occupied room'},indent=2))
 print('PASS native authored','ice acceleration, friction and deterministic continuation' if ice else 'opposite conveyors and independent occupied rooms',flush=True)

if args.ice or args.conveyors:
 surface_case();close();atexit.unregister(close);raise SystemExit(0)

def pow_case():
 advance(180);hold(1,'start',4);advance(120)
 for player in range(1,5):hold(player,'a',4);advance(80)
 wait_for(lambda:world()['ready'],1800,'native stage entry')
 cmd('menu',**{'open':True})
 for player in range(1,5):cmd('smb2_coop_actor',player=player,invulnerability=255,health=31)
 cmd('smb2_coop_actor',player=2,area=2,x=120,y=80,state=0,invulnerability=255)
 room=world()['actors'][1]['room'];pages=room_byte(room,SYMBOLS['CurrentLevelPages'])+1
 assert room_byte(room,SYMBOLS['IsHorizontalLevel'])
 terrain=bytes.fromhex(cmd('smb2_coop_room',room=room,addr=0x6000,len=pages*240)['hex'])
 offset=next(i for i,t in enumerate(terrain) if t==0x6c)
 x=offset//240*256+offset%16*16;y=offset%240//16*16
 observed['authored']={'stage':0,'area':2,'room':room,'offset':offset,'x':x,'y':y}
 observed['forced']={'room_positions_health_and_invulnerability':True,'item_enemy_or_quake_results':False}
 cmd('smb2_coop_actor',player=2,x=x,y=y-32,state=0,invulnerability=255)
 cmd('smb2_coop_actor',player=3,area=2,x=x+96,y=y-32,state=0,invulnerability=255)
 save('pow-pickup-pending');cmd('menu',**{'open':False});advance(8);hold(2,'b',8)
 held=wait_for(lambda:next((o for o in objects(room) if o['type']==0x3a and o['state']==1),None),180,'native authored POW pickup')
 wait_for(lambda:world()['actors'][1]['holding'] and world()['actors'][1]['state']==0,180,'native POW lifting completes')
 cmd('menu',**{'open':True});before=world();observed['held']={'world':before,'object':held,'objects':objects(room)}
 assert room_byte(room,0x6000+offset)!=0x6c,'Original POW terrain is consumed by native pickup'
 targets=[o for o in observed['held']['objects'] if o['type']==1 and o['state']==1 and o['collision']&4 and abs(o['x']-x)<192]
 assert targets,observed['held'];save('pow-throw-pending')
 cmd('menu',**{'open':False});advance(4);hold(2,'b',8)
 wait_for(lambda:room_byte(room,SYMBOLS['POWQuakeTimer']),180,'native POW floor impact')
 cmd('menu',**{'open':True});quake=world();timer=room_byte(room,SYMBOLS['POWQuakeTimer'])
 observed['quake']={'world':quake,'timer':timer,'objects':objects(room)};save('pow-quake')
 assert timer and not room_byte(quake['actors'][0]['room'],SYMBOLS['POWQuakeTimer']),observed['quake']
 assert not quake['actors'][1]['holding'] and all(a['health']==31 and not a['fallen'] for a in quake['actors']),quake
 cmd('menu',**{'open':False});advance(8);cmd('menu',**{'open':True})
 after=world();remaining=room_byte(room,SYMBOLS['POWQuakeTimer']);nodes=objects(room)
 observed['after']={'world':after,'timer':remaining,'objects':nodes}
 assert remaining==max(0,timer-(after['steps']-quake['steps'])),'Quake advances once per room tick, not once per local view'
 assert all(not any(n['slot']==o['slot'] and n['source']==o['source'] and n['state']==1 for n in nodes) for o in targets),observed['after']
 assert all(a['health']==31 and not a['fallen'] for a in after['actors']) and after['lives']==before['lives'] and not after['progressing'],after
 # A second visitor sees the consumed native block, including after cache inactivity.
 cmd('smb2_coop_actor',player=2,area=0,x=120,y=448,state=0,invulnerability=255)
 cmd('smb2_coop_actor',player=3,area=0,x=160,y=448,state=0,invulnerability=255)
 cmd('menu',**{'open':False});advance(8);cmd('menu',**{'open':True})
 cmd('smb2_coop_actor',player=3,area=2,x=x,y=y-32,state=0,invulnerability=255)
 assert room_byte(room,0x6000+offset)!=0x6c,'An inactive/revisited room must not recreate the consumed block'
 save('pow-revisited');cmd('screenshot',layer='picture',path=str(out/'pow.png'))
 (out/'passed.json').write_text(json.dumps({'passed':True,'forced':observed['forced'],
  'binary_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),
  'scope':'authored native POW pickup, throw, room-isolated single-tick quake, native grounded enemy defeat and persistent consumption'},indent=2))
 print('PASS native authored POW pickup/throw, shared room quake, original enemy defeat and revisit',flush=True)

if args.pow:
 pow_case();close();atexit.unregister(close);raise SystemExit(0)

def stopwatch_case():
 advance(180);hold(1,'start',4);advance(120)
 for player in range(1,5):hold(player,'a',4);advance(80)
 wait_for(lambda:world()['ready'],1800,'native stage entry')
 cmd('menu',**{'open':True})
 for player in range(1,5):cmd('smb2_coop_actor',player=player,invulnerability=255,health=31)
 room=world()['actors'][0]['room'];pages=room_byte(room,SYMBOLS['CurrentLevelPages'])+1
 terrain=bytes.fromhex(cmd('smb2_coop_room',room=room,addr=0x6000,len=pages*240)['hex'])
 offset=next(i for i,t in enumerate(terrain) if t==0x44)
 assert not room_byte(room,SYMBOLS['IsHorizontalLevel'])
 x=offset%16*16;y=offset//240*240+offset%240//16*16
 observed['authored']={'stage':0,'area':0,'room':room,'offset':offset,'x':x,'y':y}
 observed['forced']={'positions_health_invulnerability_and_four_prior_large_vegetables':True,'stopwatch_timer_enemy_motion_or_expiry':False}
 cmd('smb2_coop_actor',player=3,area=2,x=160,y=176,state=0,invulnerability=255)
 foreign=world()['actors'][2]['room']
 cmd('smb2_coop_actor',player=2,x=x,y=y-16,state=0,invulnerability=255)
 cmd('write_ram',addr=SYMBOLS['BigVeggiesPulled'],val=4)
 save('stopwatch-pickup-pending');cmd('menu',**{'open':False});advance(4);hold(2,'b',8)
 wait_for(lambda:room_byte(room,SYMBOLS['StopwatchTimer'])>240,180,'native fifth vegetable activates stopwatch')
 cmd('menu',**{'open':True});before=world();timer=room_byte(room,SYMBOLS['StopwatchTimer'])
 frozen=[o for o in objects(room) if o['state']==1 and o['type']==3]
 moving=[o for o in objects(foreign) if o['state']==1 and o['type']==1]
 observed['before']={'world':before,'timer':timer,'objects':frozen,'foreign':moving}
 assert frozen and moving and not room_byte(foreign,SYMBOLS['StopwatchTimer']),observed['before']
 assert room_byte(room,SYMBOLS['BigVeggiesPulled'])==0 and room_byte(room,0x6000+offset)!=0x44
 save('stopwatch-frozen');cmd('load_state',path=str(out/'stopwatch-frozen.cycstate'))
 assert {k:v for k,v in world().items() if k!='id'}=={k:v for k,v in before.items() if k!='id'}
 cmd('menu',**{'open':False});advance(40);cmd('menu',**{'open':True})
 after=world();remaining=room_byte(room,SYMBOLS['StopwatchTimer']);nodes=objects(room);other=objects(foreign)
 observed['frozen_after']={'world':after,'timer':remaining,'objects':nodes,'foreign':other}
 steps=after['steps']-before['steps']
 assert timer-remaining in (steps//2,(steps+1)//2),'Native stopwatch counts half-speed once per room, regardless of overlapping actors'
 for original in frozen:
  obj=next(o for o in nodes if o['slot']==original['slot'] and o['source']==original['source'])
  assert (obj['x'],obj['y'],obj['state'])==(original['x'],original['y'],1),(original,obj)
  assert obj['updates']-original['updates']==steps,(steps,original,obj)
 assert any(any(o['slot']==m['slot'] and o['source']==m['source'] and (o['x'],o['y'])!=(m['x'],m['y']) for o in other) for m in moving),observed['frozen_after']
 assert not room_byte(foreign,SYMBOLS['StopwatchTimer']),observed['frozen_after']
 cmd('menu',**{'open':False})
 wait_for(lambda:not room_byte(room,SYMBOLS['StopwatchTimer']),600,'native stopwatch expiry')
 advance(24);cmd('menu',**{'open':True});observed['expired']={'world':world(),'objects':objects(room)}
 assert any(any(o['slot']==m['slot'] and o['source']==m['source'] and (o['x'],o['y'])!=(m['x'],m['y']) for o in observed['expired']['objects']) for m in frozen),observed['expired']
 assert not observed['expired']['world']['progressing'] and observed['expired']['world']['lives']==before['lives'],observed['expired']
 with (out/'continuation.log').open('w') as f:
  result=subprocess.run([os.sys.executable,str(ROOT/'tests/smb2_coop_probe.py'),'--exe',str(exe),'--rom',str(args.rom.resolve()),
   '--out',str(out/'continuation'),'--coop-view','split','--continue-from',str(out/'stopwatch-frozen.cycstate'),'--frames-after','120','--audio'],
   cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
 assert result.returncode==0,(out/'continuation.log').read_text()
 cmd('screenshot',layer='picture',path=str(out/'stopwatch.png'))
 (out/'passed.json').write_text(json.dumps({'passed':True,'forced':observed['forced'],'binary_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),
  'scope':'original fifth vegetable pickup, shared-room enemy freeze with other room moving, native timer cadence/expiry, current save/load and deterministic full audio continuation'},indent=2))
 print('PASS native stopwatch pickup, independent rooms, shared freeze, expiry and full continuation',flush=True)

if args.stopwatch:
 stopwatch_case();close();atexit.unregister(close);raise SystemExit(0)

def star_case():
 advance(180);hold(1,'start',4);advance(120)
 for player in range(1,5):hold(player,'a',4);advance(80)
 wait_for(lambda:world()['ready'],1800,'native stage entry')
 cmd('menu',**{'open':True})
 for player,px in ((2,32),(3,64),(4,224)):
  cmd('smb2_coop_actor',player=player,x=px,y=448,state=0,invulnerability=255,health=31)
 intro=world()['actors'][0]['room'];pages=room_byte(intro,SYMBOLS['CurrentLevelPages'])+1
 terrain=bytes.fromhex(cmd('smb2_coop_room',room=intro,addr=0x6000,len=pages*240)['hex'])
 door=[i for i,t in enumerate(terrain) if t in (0x50,0x51,0x52,0x83) and not(t==0x83 and i+16<len(terrain) and terrain[i+16]==0x83)][-1]
 cmd('smb2_coop_actor',player=1,x=door%16*16,y=door//240*240+door%240//16*16-16,state=0,invulnerability=255,health=31)
 cmd('menu',**{'open':False});advance(4);hold(1,'up',8)
 wait_for(lambda:world()['actors'][0]['area']==2,180,'native P1 intro door')
 cmd('menu',**{'open':True});room=world()['actors'][0]['room']
 cmd('smb2_coop_actor',player=1,x=16,y=176,state=0,invulnerability=255)
 cmd('smb2_coop_actor',player=2,area=2,x=120,y=176,state=0,invulnerability=255,health=31)
 for player in (3,4):cmd('smb2_coop_actor',player=player,area=0,x=120,y=448,state=0,invulnerability=255,health=31)
 pages=room_byte(room,SYMBOLS['CurrentLevelPages'])+1
 terrain=bytes.fromhex(cmd('smb2_coop_room',room=room,addr=0x6000,len=pages*240)['hex'])
 cherry=next(i for i,t in enumerate(terrain) if t==0x4e)
 x=cherry//240*256+cherry%16*16;y=cherry%240//16*16
 observed['authored']={'stage':0,'area':2,'room':room,'cherry_offset':cherry,'x':x,'y':y}
 observed['forced']={'positions_health_damage_protection_and_four_prior_cherries':True,'star_creation_collection_timer_enemy_defeat_or_damage_result':False}
 cmd('smb2_coop_actor',player=2,x=x,y=y-16,state=0,invulnerability=255)
 cmd('write_ram',addr=SYMBOLS['CherryCount'],val=4)
 save('star-cherry-pending');cmd('menu',**{'open':False})
 star=wait_for(lambda:next((o for o in objects(room) if o['type']==0x45 and o['state']==1),None),180,'native fifth cherry creates star')
 cmd('menu',**{'open':True});observed['created']=star
 assert room_byte(room,0x6000+cherry)!=0x4e and room_byte(room,SYMBOLS['CherryCount'])==0
 # Position this original spawned star on safe authored ground. Its native
 # collision handler must grant the effect; no invincibility result is set.
 cmd('smb2_coop_object',room=room,slot=star['slot'],x=80,y=176)
 cmd('smb2_coop_actor',player=2,x=80,y=160,state=0,invulnerability=255)
 save('star-pickup-pending');cmd('menu',**{'open':False})
 wait_for(lambda:world()['links'][1]['star'],180,'native P2 star collection')
 cmd('menu',**{'open':True});before=world();observed['before']={'world':before,'objects':objects(room),'audio':cmd('smb2_coop_audio')}
 assert before['actors'][0]['room']==before['actors'][1]['room'] and all(before['links'][p]['star']==0 for p in (0,2,3)),before
 save('star-effect');cmd('menu',**{'open':False});advance(40);cmd('menu',**{'open':True})
 after=world();observed['timed']={'world':after,'objects':objects(room)}
 steps=after['steps']-before['steps'];elapsed=before['links'][1]['star']-after['links'][1]['star']
 assert elapsed in (steps//8,(steps+7)//8) and elapsed>0 and after['links'][1]['star']>0,(before,after)
 assert all(after['links'][p]['star']==0 for p in (0,2,3)) and all(not a['fallen'] for a in after['actors']),after
 for old in observed['before']['objects']:
  if old['type']!=1 or old['state']!=1 or old['x']>300:continue
  obj=next(o for o in observed['timed']['objects'] if o['slot']==old['slot'] and o['source']==old['source'])
  assert obj['updates']-old['updates']==steps,'The extra native player timer tail must not run enemy logic again'
 enemies=[o for o in objects(room) if o['type']==1 and o['state']==1 and o['x']<320]
 pair=next((a,b) for a in enemies for b in enemies if a['slot']!=b['slot'] and abs(a['x']-b['x'])>=40)
 for player,obj in zip((2,1),pair):
  cmd('smb2_coop_actor',player=player,x=obj['x'],y=obj['y']-16,state=0,invulnerability=0,health=31)
 observed['contacts_before']={'world':world(),'targets':pair};save('star-contact-pending')
 cmd('menu',**{'open':False});advance(8);cmd('menu',**{'open':True})
 contact=world();observed['contacts_after']={'world':contact,'objects':objects(room)}
 assert contact['actors'][0]['health']==15 and contact['actors'][1]['health']==31,observed['contacts_after']
 assert not any(o['slot']==pair[0]['slot'] and o['source']==pair[0]['source'] and o['state']==1 for o in observed['contacts_after']['objects']),observed['contacts_after']
 for player,px in ((1,16),(2,80)):cmd('smb2_coop_actor',player=player,x=px,y=176,state=0,invulnerability=255)
 last_protected=world()['steps']
 def expired():
  nonlocal last_protected
  w=world()
  if w['steps']-last_protected>=160:
   for player in range(1,5):cmd('smb2_coop_actor',player=player,invulnerability=255)
   last_protected=w['steps']
  return w if not w['links'][1]['star'] else None
 cmd('menu',**{'open':False});observed['expired']=wait_for(expired,600,'native nonanchor star expiry')
 advance(8);cmd('menu',**{'open':True});observed['restored_audio']=cmd('smb2_coop_audio')
 assert all(v['music']==1 for v in observed['restored_audio']['voices']),observed['restored_audio']
 assert observed['expired']['lives']==before['lives'] and not observed['expired']['progressing'],observed['expired']
 with (out/'continuation.log').open('w') as f:
  result=subprocess.run([os.sys.executable,str(ROOT/'tests/smb2_coop_probe.py'),'--exe',str(exe),'--rom',str(args.rom.resolve()),
   '--out',str(out/'continuation'),'--coop-view','split','--continue-from',str(out/'star-effect.cycstate'),'--frames-after','120','--audio'],
   cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
 assert result.returncode==0,(out/'continuation.log').read_text()
 (out/'passed.json').write_text(json.dumps({'passed':True,'forced':observed['forced'],'binary_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),
  'scope':'native fifth-cherry star and collection, nonanchor eight-frame countdown, isolated invincible contact/native hostile damage, original expiry/music and deterministic full audio continuation'},indent=2))
 print('PASS native star creation/contact, per-player timer, independent damage, expiry and full continuation',flush=True)

if args.star:
 star_case();close();atexit.unregister(close);raise SystemExit(0)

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

def platform_cycle_case():
 log_case=args.falling_log
 stage,area,enemy,name=(12,1,0x3b,'FallingLogs') if log_case else (10,2,0x28,'WhaleSpout')
 stage_name=f'{stage//3+1}-{stage%3+1}'
 source=ROOT/'disasm/smb2/src/levels'/str(stage//3+1)/stage_name/f'{stage_name}-area{area}-enemies.asm'
 page=0
 for line in source.read_text().splitlines():
  m=re.search(r'; Page ([0-9A-F]+)',line)
  if m:page=int(m[1],16)
  m=re.search(r'enemy \$([0-9A-F]+), \$([0-9A-F]+), Enemy_'+name,line)
  if m:x=page*256+int(m[1],16)*16;y=int(m[2],16)*16;break
 else:raise AssertionError(('Missing authored platform',source))
 observed['authored']={'stage':stage,'area':area,'enemy':name,'x':x,'y':y}
 observed['forced']={'stage_room_and_positions':True,'invulnerability_for_riding':True,'health_for_damage_control':not log_case,'platform_phase_motion_contact_or_cycle':False}
 advance(180);hold(1,'start',4);advance(120)
 for addr,val in ((0x4e7,stage),(0x531,stage),(0x635,stage//3)):cmd('write_ram',addr=addr,val=val)
 for player in range(1,5):hold(player,'a',4);advance(80)
 wait_for(lambda:world()['ready'],1800,'native campaign entry')
 for player in range(1,5):cmd('smb2_coop_actor',player=player,invulnerability=255)
 cmd('smb2_coop_actor',player=2,area=area,x=x-64,y=y-32 if log_case else 96,invulnerability=255)
 room=world()['actors'][1]['room']
 obj=wait_for(lambda:next((o for o in objects(room) if o['type']==enemy and o['x']==x and (log_case or 112<=o['y']<=144)),None),180,'authored native platform activation')
 cmd('menu',**{'open':True})
 obj=next(o for o in objects(room) if o['slot']==obj['slot'])
 slot,identity=obj['slot'],obj['source']
 def platform():return next(o for o in objects(room) if o['slot']==slot and o['type']==enemy and o['state']==1)
 def inspect(label):
  observed[label]={'world':world(),'object':platform()}
  assert sum(o['type']==enemy and o['source']==identity for o in objects(room))==1,'An authored platform must stay unique'
  return observed[label]
 for player,dx in ((2,-4),(3,12)):
  kw={'area':area} if player==3 else {}
  cmd('smb2_coop_actor',player=player,x=obj['x']+dx,y=obj['y']-32,state=0,invulnerability=255,**kw)
 before=inspect('riding_before');save('platform-riding-pending')
 cmd('menu',**{'open':False});advance(24 if log_case else 12);cmd('menu',**{'open':True})
 after=inspect('riding_after');w=after['world'];a=w['actors'];o=after['object']
 assert o['updates']-before['object']['updates']==w['steps']-before['world']['steps'],'One native update per world step, including overlapping views'
 assert a[0]['area']==a[3]['area']==0 and a[1]['room']==a[2]['room'] and not w['progressing'],w
 assert abs((o['y']-a[1]['y'])-(31 if log_case else 29))<=2,(o,a)
 if log_case:
  assert abs(o['y']-a[2]['y']-31)<=2,(o,a)
  # Test the other player BELOW the log, where they cannot inherit a landing.
  cmd('smb2_coop_actor',player=3,x=o['x']+12,y=o['y']+12,state=0,invulnerability=255)
 else:
  assert a[1]['y']<before['world']['actors'][1]['y']-8 and a[2]['y']>=before['world']['actors'][2]['y'],(before,after)
  # Remove only damage protection and position the side-contact prerequisite.
  # The native spout contact must invoke DamagePlayer and reduce P3's health.
  cmd('smb2_coop_actor',player=3,x=o['x'],y=o['y']+16,state=0,invulnerability=0,health=31)
 pending=inspect('contact_before');save('platform-contact-pending')
 cmd('menu',**{'open':False});advance(12);cmd('menu',**{'open':True})
 after_contact=inspect('contact_after');a=after_contact['world']['actors']
 if log_case:
  assert a[2]['y']>=pending['world']['actors'][2]['y'] and a[1]['y']<a[2]['y']-24,(pending,after_contact)
 else:
  assert a[2]['health']<31 and all(a[p]['health']==31 for p in (0,1,3)),after_contact
 cmd('menu',**{'open':False});advance(4);hold(2,'b',8);advance(12)
 assert not world()['actors'][1]['holding'],'The original unliftable platform must not become a held item'
 if log_case:
  wait_for(lambda:platform()['phase_mode']==1,240,'native falling-log descent')
  save('platform-cycle-pending')
  wait_for(lambda:platform()['phase_mode']==0,400,'native falling-log reset')
 else:
  wait_for(lambda:platform()['y']==224,256,'native whale-spout dormant phase')
  save('platform-cycle-pending')
  wait_for(lambda:platform()['y']<144,180,'native whale-spout repeat rise')
 cmd('menu',**{'open':True});inspect('cycle_after')
 cmd('screenshot',layer='picture',path=str(out/'platform-cycle.png'))
 (out/'passed.json').write_text(json.dumps({'passed':True,'mechanic':name,'forced':observed['forced'],'binary_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),'scope':'original authored activation, native platform motion/contact, shared identity, single AI tick and native repeat cycle'},indent=2))
 print('PASS native',name,'riding/contact, shared activation, one update per world step and original cycle',flush=True)

if args.falling_log or args.whale:
 platform_cycle_case();close();atexit.unregister(close);raise SystemExit(0)

def climb_case():
 advance(180);hold(1,'start',4);advance(120)
 for player in range(1,5):hold(player,'a',4);advance(80)
 wait_for(lambda:world()['ready'],1800,'native campaign entry')
 for player in range(1,5):cmd('smb2_coop_actor',player=player,invulnerability=255)
 cmd('smb2_coop_actor',player=2,area=1,x=120,y=80,invulnerability=255)
 room=world()['actors'][1]['room'];assert not room_byte(room,SYMBOLS['IsHorizontalLevel'])
 pages=room_byte(room,SYMBOLS['CurrentLevelPages'])+1
 terrain=bytes.fromhex(cmd('smb2_coop_room',room=room,addr=0x6000,len=pages*240)['hex'])
 runs=[]
 for col in range(16):
  run=[]
  for row in range(pages*15):
   if terrain[row*16+col] in (0xc2,0xc3,0xd4):run.append(row*16)
   else:
    if run:runs.append((col*16,run));run=[]
  if run:runs.append((col*16,run))
 x,ys=max(runs,key=lambda r:len(r[1]));exit_x=next(r[0] for r in runs if r[1][0]==0)
 observed['authored']={'level':0,'area':1,'vine_x':x,'vine_y':ys,'top_vine_x':exit_x}
 observed['forced']={'room_positions_and_invulnerability':True,'climbing_transition_state_or_result':False}
 cmd('menu',**{'open':True})
 for player,y in ((2,ys[0]+32),(3,ys[0]+96)):
  kw={'area':1} if player==3 else {}
  cmd('smb2_coop_actor',player=player,x=x,y=y,state=0,invulnerability=255,**kw)
 observed['before']=world();save('climb-opposite-pending')
 cmd('menu',**{'open':False});advance(4);hold(2,'up',40);hold(3,'down',40)
 def moved_oppositely():
  w=world();a=w['actors'];b=observed['before']['actors']
  return w if a[1]['state']==a[2]['state']==1 and a[1]['y']<b[1]['y']-8 and a[2]['y']>b[2]['y']+16 else None
 # Retain the actual successful observation. A later pause request can arrive
 # after the downward climber has legitimately reached the vine's end.
 observed['opposite']=wait_for(moved_oppositely,60,'opposite native climbing before reaching the vine end')
 cmd('menu',**{'open':True});a=observed['opposite']['actors']
 assert a[1]['state']==a[2]['state']==1 and a[1]['y']<observed['before']['actors'][1]['y']-8 and a[2]['y']>observed['before']['actors'][2]['y']+16,observed['opposite']
 hold(2,'up',1);hold(3,'down',1)
 cmd('smb2_coop_actor',player=3,area=2,x=120,y=176,state=0,invulnerability=255)
 cmd('smb2_coop_actor',player=2,x=exit_x,y=16,state=0,invulnerability=255)
 # Read the real decoded pointer. Neither the result area nor native state3
 # is supplied by the test: original climbing and pointer handlers choose it.
 destination=room_byte(room,SYMBOLS['AreaPointersByPage']+1)>>4
 def checkpoint(name,button):
  start=frame();save(name)
  (out/(name+'.input')).write_text(f'{start} -\n{start+4} 2:{button}\n{start+404} 2:-\n')
 checkpoint('climb-exit-pending','UP')
 cmd('menu',**{'open':False});advance(4);hold(2,'up',400)
 wait_for(lambda:world()['actors'][1]['state']==3,120,'native upward vine exit animation')
 save('climb-travel-pending')
 wait_for(lambda:world()['actors'][1]['area']==destination,400,'native upward vine area pointer')
 wait_for(lambda:world()['actors'][1]['state']==1,240,'native upward vine entrance completion')
 cmd('menu',**{'open':True});observed['arrived']=world();a=observed['arrived']['actors']
 assert a[0]['area']==a[3]['area']==0 and a[2]['area']==2 and not observed['arrived']['progressing'],observed['arrived']
 target=a[1]['room'];return_area=room_byte(target,SYMBOLS['AreaPointersByPage']+1)>>4
 assert return_area==1,return_area
 hold(2,'up',1);checkpoint('climb-return-pending','DOWN')
 cmd('menu',**{'open':False});advance(4);hold(2,'down',400)
 wait_for(lambda:world()['actors'][1]['state']==3,120,'native downward vine exit animation')
 save('climb-return-travel-pending')
 wait_for(lambda:world()['actors'][1]['area']==return_area,400,'native downward vine return pointer')
 wait_for(lambda:world()['actors'][1]['state']==1,240,'native downward vine entrance completion')
 cmd('menu',**{'open':True});observed['returned']=world();a=observed['returned']['actors']
 assert a[1]['room']==room and a[0]['area']==a[3]['area']==0 and a[2]['area']==2 and not observed['returned']['progressing'],observed['returned']
 cmd('screenshot',layer='picture',path=str(out/'climb-returned.png'))
 (out/'passed.json').write_text(json.dumps({'passed':True,'forced':observed['forced'],'binary_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),'scope':'opposite native climbing, independent upward area exit, cached downward return and both original entrance animations'},indent=2))
 print('PASS opposite native climbing, independent vine exit and cached return with original entrance handlers',flush=True)

if args.climb:
 climb_case();close();atexit.unregister(close);raise SystemExit(0)

def quicksand_case():
 fast=args.quicksand_fast;stage=4 if fast else 3;area=1 if fast else 0;tile=0x8b if fast else 0x8a
 interval=24 if fast else 240
 advance(180);hold(1,'start',4);advance(120)
 for addr,val in ((0x4e7,stage),(0x531,stage),(0x635,1)):cmd('write_ram',addr=addr,val=val)
 for player in range(1,5):hold(player,'a',4);advance(80)
 wait_for(lambda:world()['ready'],1800,'native desert stage entry')
 cmd('menu',**{'open':True})
 if fast:cmd('smb2_coop_actor',player=2,area=area,x=120,y=80,state=0,invulnerability=255)
 room=world()['actors'][1]['room']
 terrain=bytes.fromhex(cmd('smb2_coop_room',room=room,addr=0x6000,len=2400)['hex'])
 i=next(i for i,t in enumerate(terrain) if t==tile)
 x=i//240*256+i%16*16;y=i%240//16*16
 assert all(terrain[i+16*n]==tile for n in range(5)),i
 origins=((y-32)&16,(y-16)&16)
 observed['authored']={'stage':stage,'area':area,'offset':i,'x':x,'y':y,'tile':tile,'origins':origins,'interval':interval}
 observed['forced']={'stage_positions_invulnerability_and_health':True,'quicksand_origin_depth_motion_death_or_jump_result':False}
 for player in range(1,5):cmd('smb2_coop_actor',player=player,invulnerability=255,health=31)
 cmd('smb2_coop_actor',player=2,x=x+32,y=y-32,state=0,invulnerability=255)
 save('quicksand-alone-pending')
 cmd('menu',**{'open':False});advance(interval);cmd('menu',**{'open':True})
 observed['alone']=world();a=observed['alone']['actors'][1]
 assert a['state']==0 and not a['fallen'] and a['y']>y-24,observed['alone']
 cmd('load_state',path=str(out/'quicksand-alone-pending.cycstate'))
 cmd('smb2_coop_actor',player=3,x=x+80,y=y-16,state=0,invulnerability=255,**({'area':area} if fast else {}))
 cmd('menu',**{'open':False});advance(4);cmd('menu',**{'open':True})
 observed['overlap_before']=world();a=observed['overlap_before']['actors']
 assert a[1]['quicksand'] and a[2]['quicksand'] and (a[1]['sand_origin'],a[2]['sand_origin'])==origins,observed['overlap_before']
 save('quicksand-overlap-pending')
 cmd('menu',**{'open':False});advance(interval);cmd('menu',**{'open':True})
 observed['overlap_after']=world();a=observed['overlap_after']['actors']
 assert all(a[p]['state']==0 and not a[p]['fallen'] and a[p]['quicksand'] for p in (1,2)),observed['overlap_after']
 # TCP observations can pause on different world steps. The original sink
 # velocity is1/16px per step (slow) or8/16px (fast), so compare equal native
 # time rather than a fixed pixel allowance that hides timing differences.
 extra=observed['overlap_after']['steps']-observed['alone']['steps']
 drift=a[1]['y']-observed['alone']['actors'][1]['y']
 assert abs(drift*16-extra*(8 if fast else 1))<=16 and a[2]['y']-a[1]['y']==16,observed['overlap_after']
 assert (a[1]['sand_origin'],a[2]['sand_origin'])==origins and observed['overlap_after']['lives']==3,observed['overlap_after']
 save('quicksand-sinking')
 cmd('screenshot',layer='picture',path=str(out/'quicksand-sinking.png'))
 # Current-build loading must retain both origins and depths exactly.
 before={k:v for k,v in observed['overlap_after'].items() if k!='id'}
 cmd('load_state',path=str(out/'quicksand-sinking.cycstate'))
 assert {k:v for k,v in world().items() if k!='id'}==before
 cmd('load_state',path=str(out/'quicksand-overlap-pending.cycstate'))
 save('quicksand-jump-pending')
 cmd('menu',**{'open':False});advance(4)
 observed['jump_start']=world()
 if fast:
  # A reduced jump is brief. Use the existing frame-scripted continuation
  # probe so host scheduling cannot skip its peak between TCP observations.
  cmd('menu',**{'open':True})
  checkpoint=out/'quicksand-jump-pending.cycstate'
  first=struct.unpack_from('<I',checkpoint.read_bytes(),28)[0]
  timeline=out/'fast-jump.input';timeline.write_text(f'0 -\n{first+5} 2:A\n{first+13} -\n')
  with (out/'fast-jump.log').open('w') as f:
   result=subprocess.run([os.sys.executable,str(ROOT/'tests/smb2_coop_probe.py'),'--exe',str(exe),
    '--rom',str(args.rom.resolve()),'--out',str(out/'fast-jump'),'--coop-view','split','--continue-from',str(checkpoint),
    '--continue-input',str(timeline),'--frames-after','9','--expect-level','4'],
    cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  assert result.returncode==0,(out/'fast-jump.log').read_text()
  cmd('load_state',path=str(out/'fast-jump/native.cycstate'))
  jumped=world()
  assert jumped['actors'][1]['y']<observed['jump_start']['actors'][1]['y'] and jumped['actors'][1]['buttons']&0x80 and jumped['links'][1]['vy']<0,jumped
 else:hold(2,'a',8)
 def escaped():
  w=world()
  return w if w['actors'][1]['y']<y-34 and not w['actors'][1]['quicksand'] else None
 if not fast:jumped=wait_for(escaped,120,'native quicksand jump escape')
 observed['jumped']=jumped;a=jumped['actors']
 assert a[2]['quicksand'] and not a[2]['fallen'] and a[2]['y']>=observed['overlap_before']['actors'][2]['y'],jumped
 assert not jumped['progressing'] and all(not a[p]['quicksand'] for p in (0,3)),jumped
 hold(2,'a',1);cmd('menu',**{'open':True});cmd('load_state',path=str(out/'quicksand-sinking.cycstate'))
 for player in (2,3):cmd('smb2_coop_actor',player=player,invulnerability=255,health=31)
 save('quicksand-death-pending')
 cmd('menu',**{'open':False});advance(96 if fast else 240);cmd('menu',**{'open':True})
 observed['native_death']=world();a=observed['native_death']['actors']
 assert all(a[p]['state']==7 or a[p]['fallen'] for p in (1,2)),observed['native_death']
 assert a[1]['health']==a[2]['health']==0,'The original KillPlayer handler clears health'
 assert all(not a[p]['fallen'] and a[p]['state']==0 for p in (0,3)) and observed['native_death']['lives']==3,observed['native_death']
 save('quicksand-native-death')
 (out/'passed.json').write_text(json.dumps({'passed':True,'fast':fast,'forced':observed['forced'],'binary_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),'scope':'actual authored quicksand, independent native entry-height/depth/sinking/death, exact current load and P2-only native '+('reduced jump' if fast else 'jump escape')},indent=2))
 print('PASS native quicksand origins, independent sinking/death, current load and '+('reduced jump' if fast else 'jump escape'),flush=True)

if args.quicksand or args.quicksand_fast:
 quicksand_case();close();atexit.unregister(close);raise SystemExit(0)

def dig_case():
 sand_state=int(re.search(r'^EnemyState_Sand\s*=\s*\$([0-9A-F]+)',(ROOT/'disasm/smb2/src/defs.asm').read_text(),re.M)[1],16)
 advance(180);hold(1,'start',4);advance(120)
 for addr,val in ((0x4e7,3),(0x531,3),(0x635,1)):cmd('write_ram',addr=addr,val=val)
 for player in range(1,5):hold(player,'a',4);advance(80)
 wait_for(lambda:world()['ready'],1800,'native stage2-1 entry')
 for player in range(1,5):cmd('smb2_coop_actor',player=player,invulnerability=255,health=31)
 cmd('menu',**{'open':True});cmd('smb2_coop_actor',player=2,area=1,x=120,y=80,invulnerability=255)
 room=world()['actors'][1]['room'];assert not room_byte(room,SYMBOLS['IsHorizontalLevel'])
 pages=room_byte(room,SYMBOLS['CurrentLevelPages'])+1
 terrain=bytes.fromhex(cmd('smb2_coop_room',room=room,addr=0x6000,len=pages*240)['hex'])
 i=next(i for i,t in enumerate(terrain) if t==0x93 and terrain[i+16]==0x93 and terrain[i+32]==0x93)
 x=i%16*16;y=i//240*240+i%240//16*16
 observed['authored']={'stage':3,'area':1,'room':room,'offset':i,'x':x,'y':y}
 observed['forced']={'stage_room_positions_invulnerability_health':True,'digging_tiles_particles_collision_or_expiry':False}
 cmd('smb2_coop_actor',player=2,x=x,y=y-32,state=0,invulnerability=255)
 save('dig-first-pending');cmd('menu',**{'open':False});advance(8);hold(2,'b',8)
 wait_for(lambda:room_byte(room,0x6000+i)!=0x93,120,'native first sand tile dig')
 cmd('menu',**{'open':True});observed['first_dig']={'world':world(),'objects':objects(room),'tile':room_byte(room,0x6000+i)}
 assert observed['first_dig']['tile']==0x40 and room_byte(room,0x6000+i+16)==0x93,observed['first_dig']
 sand=[o for o in observed['first_dig']['objects'] if o['state']==sand_state];assert len(sand)==1,observed['first_dig']
 save('dig-particle-pending');hold(2,'b',1);cmd('menu',**{'open':False})
 wait_for(lambda:not any(o['state']==sand_state for o in objects(room)),100,'native sand particle expiry')
 cmd('menu',**{'open':True})
 cmd('smb2_coop_actor',player=2,x=x+48,y=y-32,state=0,invulnerability=255)
 cmd('smb2_coop_actor',player=3,area=1,x=x,y=y-32,state=0,invulnerability=255)
 save('dig-shared-collision-pending');cmd('menu',**{'open':False});advance(20);cmd('menu',**{'open':True})
 observed['shared_hole']=world();a=observed['shared_hole']['actors']
 assert a[2]['room']==room and a[2]['y']>=y-24 and a[1]['y']==y-32,observed['shared_hole']
 save('dig-second-pending');cmd('menu',**{'open':False});advance(4);hold(3,'b',8)
 wait_for(lambda:room_byte(room,0x6000+i+16)==0x40,120,'native second-player deeper sand dig')
 hold(3,'b',1);advance(40);cmd('menu',**{'open':True})
 assert room_byte(room,0x6000+i)==room_byte(room,0x6000+i+16)==0x40 and room_byte(room,0x6000+i+32)==0x93
 assert not any(o['state']==sand_state for o in objects(room)),'Native particles must retire'
 for player in (2,3):cmd('smb2_coop_actor',player=player,area=0,x=120,y=128,state=0,invulnerability=255)
 observed['inactive']=world();assert all(a['room']!=room for a in observed['inactive']['actors'])
 save('dig-inactive-room');cmd('load_state',path=str(out/'dig-inactive-room.cycstate'))
 cmd('smb2_coop_actor',player=4,area=1,x=x,y=y-32,state=0,invulnerability=255)
 save('dig-revisit-pending');cmd('menu',**{'open':False});advance(32);cmd('menu',**{'open':True})
 observed['revisited']=world();a=observed['revisited']['actors']
 assert a[3]['room']==room and a[3]['y']>=y-8 and room_byte(room,0x6000+i)==room_byte(room,0x6000+i+16)==0x40,observed['revisited']
 assert not any(o['state']==sand_state for o in objects(room)) and not observed['revisited']['progressing']
 cmd('screenshot',layer='picture',path=str(out/'dig-revisited.png'))
 (out/'passed.json').write_text(json.dumps({'passed':True,'forced':observed['forced'],'binary_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),'scope':'original B sand digging/particle expiry, another player falls through the shared edit and digs deeper, inactive room save/load and third-player native collision revisit'},indent=2))
 print('PASS native sand digging, shared terrain collision, particle expiry and inactive saved-room revisit',flush=True)

if args.dig:
 dig_case();close();atexit.unregister(close);raise SystemExit(0)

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
hold(2,'a',1) # Release jump before the menu's all-seats release gate.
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
