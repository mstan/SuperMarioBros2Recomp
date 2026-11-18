"""Qualify authored potion/Subspace warp jars through their native input handlers.

Stage/room access, positioning, health protection and one waiting teammate are
forced. Potion pickup, throwing, the generated door, Subspace entry, jar Down
collision and the resulting team warp are native. No desktop automation or
elapsed-time termination; each active-game wait has a finite guest workload.
"""
import argparse,atexit,hashlib,json,os,re,shutil,socket,subprocess,time,zlib
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SYMBOLS={k:int(v,0) for k,v in re.findall(r'#define SMB2_(\w+) (0x[0-9A-F]+|[0-9]+)',(ROOT/'smb2_symbols.h').read_text())}
ap=argparse.ArgumentParser(description=__doc__)
for key in ('exe','rom','out'):ap.add_argument('--'+key,type=Path,required=True)
ap.add_argument('--stage',type=int,choices=(2,6,10,14),required=True)
args=ap.parse_args();exe=args.exe.resolve();out=args.out.resolve()
assert zlib.crc32(args.rom.read_bytes()[16:])==0x57ac67af,'Supported SMB2 USA PRG0 ROM required'
out.mkdir(parents=True,exist_ok=False)
shutil.copytree(exe.parent/'mods/packages',out/'mods/packages')
(out/'config.ini').write_text('[Audio]\nEnabled=1\nVolume=0\n[Video]\nFullscreen=0\n')
with socket.socket() as reserve:reserve.bind(('127.0.0.1',0));port=reserve.getsockname()[1]
env={k:v for k,v in os.environ.items() if not k.startswith(('NES_NET_','NES_RB_','RNET_SIM_','RNET_RB_','NES_LOBBY_'))}
env.update(NESRECOMP_NO_LAUNCHER='1',SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy',NESRECOMP_REPLAY_DIR=str(out/'diagnostics'))
log=(out/'run.log').open('w');p=subprocess.Popen([str(exe),str(args.rom.resolve()),'--coop-players','4','--coop-view','split','--hidden','--no-save',
 '--config',str(out/'config.ini'),'--mods-root',str(out/'mods'),'--tcp',str(port),'--exit-after','24000'],cwd=out,env=env,
 stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
print('test-owned authored warp PID',p.pid,flush=True)
while True:
 if p.poll() is not None:raise RuntimeError((out/'run.log').read_text())
 try:sock=socket.create_connection(('127.0.0.1',port),timeout=.5);break
 except (ConnectionRefusedError,socket.timeout):time.sleep(.01)
sock.settimeout(None);stream=sock.makefile('rwb',buffering=0);seq=0;observed={}
def cmd(command,**kw):
 global seq
 seq+=1;stream.write((json.dumps(dict(id=seq,cmd=command,**kw))+'\n').encode());raw=stream.readline()
 if not raw:raise RuntimeError('Owned warp game closed TCP')
 reply=json.loads(raw);assert reply.get('ok'),reply;return reply
def close():
 (out/'observed.json').write_text(json.dumps(observed,indent=2))
 if p.poll() is None:
  try:cmd('quit')
  except (OSError,RuntimeError,ValueError,AssertionError) as error:print('Owned warp quit failed',p.pid,error,flush=True);return
 p.wait();log.close()
atexit.register(close)
def world():
 value=cmd('smb2_coop_world');assert not value['failures'],value;return value
def frame():return cmd('state')['frame']
def advance(n):
 end=frame()+n
 while frame()<end:time.sleep(.001)
def hold(player,name,n=8):cmd('action',player=player,name=name,frames=n)
def save(name):cmd('save_state',path=str(out/(name+'.cycstate')))
def room_byte(room,address):return int(cmd('smb2_coop_room',room=room,addr=address,len=1)['hex'],16)
def objects(room):return cmd('smb2_coop_objects',room=room)['objects']
def wait_for(predicate,budget,label):
 end=frame()+budget
 while True:
  found=predicate()
  if found:return found
  if frame()>=end:
   observed['failed_gate']={'label':label,'world':world()};save('failed-gate')
   raise AssertionError(('Finite native workload exhausted',label,observed['failed_gate']))
  time.sleep(.001)
def decoded(room):
 pages=room_byte(room,SYMBOLS['CurrentLevelPages'])+1
 return bytes.fromhex(cmd('smb2_coop_room',room=room,addr=0x6000,len=pages*240)['hex']),room_byte(room,SYMBOLS['IsHorizontalLevel'])
def xy(offset,horizontal):return ((offset//240*256 if horizontal else 0)+offset%16*16,(0 if horizontal else offset//240*240)+offset%240//16*16)

advance(180);hold(1,'start',4);advance(120)
for addr,val in ((0x4e7,args.stage),(0x531,args.stage),(0x635,args.stage//3)):cmd('write_ram',addr=addr,val=val)
for player in range(1,5):hold(player,'a',4);advance(80)
wait_for(lambda:world()['ready'],1800,'native campaign entry');cmd('menu',**{'open':True})
initial=world();characters=[a['character'] for a in initial['actors']]
assert len(characters)==4 and all(a['level']==args.stage for a in initial['actors']),initial
for player in range(1,5):cmd('smb2_coop_actor',player=player,invulnerability=255,health=31)
# Keep the spectators on an actual safe platform in their original area.
main_room=initial['actors'][0]['room'];terrain,horizontal=decoded(main_room)
top=lambda t:t>=(0x12,0x60,0x91,0xca)[t>>6]
body=lambda t:t>=(0x18,0x69,0x98,0xd5)[t>>6]
platform=None
for width in (5,2,1):
 for i,tile in enumerate(terrain):
  if i%16+width>16 or xy(i,horizontal)[1]<32 or (horizontal and i%240<32):continue
  if all(top(terrain[j]) and terrain[j]!=0x1a and not body(terrain[j-16]) and not body(terrain[j-32]) for j in range(i,i+width)):
   platform=(i,width);break
 if platform:break
assert platform,'Initial area needs a safe spectator platform'
px,py=xy(platform[0],horizontal)
for player,dx in ((1,0),(3,16 if platform[1]>=2 else 0),(4,32 if platform[1]>=5 else 0)):
 cmd('smb2_coop_actor',player=player,x=px+dx,y=py-32,state=0,invulnerability=255)

table=(ROOT/'disasm/smb2/src/levels/level-data-pointers.asm').read_text().split('LevelDataPointersHi:')[0]
groups=re.findall(r'; Level (\d-\d)\s*\n(.*?)(?=\s*; Level|\Z)',table,re.S)
level,group=groups[args.stage];wn,sn=level.split('-');jars=[];potions=[]
for area,label in enumerate(re.findall(r'\.db <(LevelData_\w+)',group)):
 if label!=f'LevelData_{wn}_{sn}_Area{area}':continue
 source=ROOT/'disasm/smb2/src/levels'/wn/level/f'{level}-area{area}.asm'
 if 'levelHeader ' not in source.read_text():continue
 cmd('smb2_coop_actor',player=2,area=area,x=120,y=80,state=0,invulnerability=255)
 room=world()['actors'][1]['room'];terrain,horizontal=decoded(room)
 for offset,tile in enumerate(terrain):
  if tile not in (0x49,0x74):continue
  x,y=xy(offset,horizontal);item=dict(area=area,room=room,offset=offset,x=x,y=y,tile=tile)
  (jars if tile==0x74 else potions).append(item)
observed['authored']={'stage':args.stage,'jars':jars,'potions':potions}
assert jars and potions,observed['authored']
jar=min(jars,key=lambda j:min((100000 if q['area']!=j['area'] else abs(q['x']-j['x'])+abs(q['y']-j['y'])) for q in potions))
potion=min(potions,key=lambda q:(q['area']!=jar['area'],abs(q['x']-jar['x'])+abs(q['y']-jar['y'])))
observed['chosen']={'jar':jar,'potion':potion}
observed['forced']={'stage_room_access_positions_protection_and_waiting_teammate':True,'potion_pickup_throw_door_subspace_jar_or_warp_result':False}
print('Authored warp setup',json.dumps(observed['chosen']),flush=True)

cmd('smb2_coop_actor',player=2,area=potion['area'],x=potion['x'],y=potion['y']-16,state=0,invulnerability=255)
save('potion-pickup-pending');cmd('menu',**{'open':False});advance(8);hold(2,'b',8)
def carried():
 w=world();a=w['actors'][1]
 return w if a['holding'] and a['state']==0 and any(o['slot']==a['carried'] and o['type']==0x3e for o in objects(a['room'])) else None
observed['potion_pulled']=wait_for(carried,240,'native authored grass potion pickup/lifting')
cmd('menu',**{'open':True})
# A stationary native throw drops the bottle one tile to the right. Both
# player and bottle need real support; the 4-2 jar is surrounded by water.
terrain,horizontal=decoded(jar['room']);supports=[]
for i in range(32,len(terrain)-1):
 if i%16==15:continue
 x,y=xy(i,horizontal)
 if abs(x-jar['x'])>112 or abs(y-jar['y'])>48:continue
 if all(top(terrain[j]) and terrain[j]!=0x1a and not body(terrain[j-16]) and not body(terrain[j-32]) for j in (i,i+1)):
  supports.append((x,y))
assert supports,('Native potion throw needs support near the authored jar',jar)
throw_x,throw_y=min(supports,key=lambda q:abs(q[0]-(jar['x']-64))+abs(q[1]-jar['y']))
observed['throw_support']={'x':throw_x,'y':throw_y}
cmd('smb2_coop_actor',player=2,area=jar['area'],x=throw_x,y=throw_y-32,state=0,invulnerability=255)
prior=world()['actors'][3];cmd('smb2_coop_actor',player=4,y=prior['y']+512,state=7)
save('potion-throw-pending');cmd('menu',**{'open':False});advance(8);hold(2,'b',8)
door=wait_for(lambda:next((o for o in objects(jar['room']) if o['type']==0x3c and o['state']==1 and not o['phase_timer']),None),240,'native thrown potion creates ready door')
cmd('menu',**{'open':True});observed['door']={'object':door,'world':world()}
cmd('smb2_coop_actor',player=2,x=door['x'],y=door['y'],state=0,invulnerability=255)
save('subspace-entry-pending');cmd('menu',**{'open':False});advance(8);hold(2,'up',8)
def in_subspace():
 w=world();return w if w['actors'][1]['subarea']==2 else None
entered=wait_for(in_subspace,240,'native potion door entry');cmd('menu',**{'open':True});observed['subspace']=entered
actor=entered['actors'][1];subroom=actor['room']
assert actor['return_room']==jar['room']+1 and all(entered['actors'][p]['subarea']==0 for p in (0,2,3)),entered
subtiles=bytes.fromhex(cmd('smb2_coop_room',room=subroom,addr=SYMBOLS['SubAreaTileLayout'],len=240)['hex'])
subjars=[i for i,t in enumerate(subtiles) if t==0x74]
observed['generated_jars']=subjars
assert subjars,('Authored warp jar must be inside the generated native window',observed)
offset=subjars[0]
cmd('smb2_coop_actor',player=2,x=2560+offset%16*16,y=offset//16*16-32,state=0,invulnerability=255)
before=world();observed['warp_before']=before;save('warp-entry-pending')
assert before['actors'][3]['fallen'],'The revival assertion requires an actually waiting teammate before warp entry'
source=(ROOT/'disasm/smb2/src/prg-e-f.asm').read_text().split('WarpDestinations:')[1]
dest_world=int(re.findall(r'^\s*\.db \$([0-9A-Fa-f]+)',source,re.M)[args.stage//3],16)
destination=next(i for i,(name,_) in enumerate(groups) if name==f'{dest_world+1}-1')
cmd('menu',**{'open':False});advance(8);hold(2,'down',24)
def team_arrived():
 w=world()
 return w if w['ready'] and len(w['actors'])==4 and all(a['level']==destination for a in w['actors']) else None
arrived=wait_for(team_arrived,3000,'native warp fanfare, retained roster and team destination')
cmd('menu',**{'open':True});observed['arrived']=arrived
assert [a['character'] for a in arrived['actors']]==characters and all(not a['fallen'] and a['state']!=7 for a in arrived['actors']),arrived
assert (arrived['lives'],arrived['continues'],arrived['coins'])==(before['lives'],before['continues'],before['coins']),arrived
# Allow native per-character sprite updates before capturing destination play.
cmd('menu',**{'open':False});advance(32);cmd('menu',**{'open':True})
settled=world();observed['settled']=settled
assert settled['ready'] and all(a['level']==destination and not a['fallen'] for a in settled['actors']),settled
assert [a['character'] for a in settled['actors']]==characters,settled
save('warp-complete');cmd('screenshot',layer='picture',path=str(out/'warp-complete.png'))
(out/'passed.json').write_text(json.dumps({'passed':True,'stage':args.stage,'destination':destination,'forced':observed['forced'],
 'binary_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),
 'scope':'original authored potion pickup/throw, generated Subspace door, actual Down collision on original nonenterable jar, native team warp with retained roster/resources and waiting-seat revival'},indent=2))
print('PASS authored native warp',args.stage,'to',destination,flush=True)
close();atexit.unregister(close)
