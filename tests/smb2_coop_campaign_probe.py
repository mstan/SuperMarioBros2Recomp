"""Native stage exits and world bosses with separated co-op seats.

Uses the game's TCP interface, actual SDL action rows, isolated settings and
finite guest-frame workloads. Boss death is forced; native death, door, exit
and campaign handlers must then run. No desktop automation or elapsed kills.
"""
import argparse,atexit,json,os,re,shutil,socket,subprocess,time,hashlib
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SYMBOLS={k:int(v,16) for k,v in re.findall(r'#define SMB2_(\w+) (0x[0-9A-F]+)',(ROOT/'smb2_symbols.h').read_text())}
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('--exe',type=Path,required=True)
ap.add_argument('--rom',type=Path,required=True)
ap.add_argument('--out',type=Path,required=True)
ap.add_argument('--stage',type=int,choices=range(20),default=2,help='Native campaign index; 19 checks the Hawkmouth boss passage to Wart')
args=ap.parse_args();exe=args.exe.resolve();out=args.out.resolve();out.mkdir(parents=True,exist_ok=False)
shutil.copytree(exe.parent/'mods/packages',out/'mods/packages')
(out/'config.ini').write_text('[Audio]\nEnabled=1\nVolume=0\n[Video]\nFullscreen=0\n')
with socket.socket() as reserve:reserve.bind(('127.0.0.1',0));port=reserve.getsockname()[1]
env={k:v for k,v in os.environ.items() if not k.startswith(('NES_NET_','NES_RB_','RNET_SIM_','RNET_RB_'))}
env.update(NESRECOMP_NO_LAUNCHER='1',SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy',NESRECOMP_REPLAY_DIR=str(out/'diagnostics'))
log=(out/'run.log').open('w')
p=subprocess.Popen([str(exe),str(args.rom.resolve()),'--coop-players','4','--coop-view','split','--hidden','--no-save','--config',str(out/'config.ini'),
 '--mods-root',str(out/'mods'),'--tcp',str(port),'--uncapped','--exit-after','24000'],cwd=out,env=env,stdout=log,stderr=subprocess.STDOUT,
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
def finish_stage(label):
 wait_for(lambda:world()['progressing'],240,'native stage exit')
 observed['after_exit']=world()
 assert observed['after_exit']['finisher']==2,observed['after_exit']
 if 'authored_exit' in observed:
  e=observed['authored_exit'];hx,hy=e['placements']['HawkmouthLeft']
  expected=hx//256 if e['horizontal'] else hy//240
  observed['exit_page']=observed['after_exit']['links'][1]['exit_page']
  assert observed['after_exit']['links'][1]['exit_page_pending'],observed['after_exit']
  assert observed['exit_page']==expected,(observed['exit_page'],expected)
 advance(220);save('bonus-pending')
 before_bonus=cmd('read_ram',addr=0x29,len=3)['hex']
 assert all(bytes.fromhex(before_bonus)),('Native reels must be running',before_bonus)
 hold(1,'a');advance(40)
 assert cmd('read_ram',addr=0x29,len=3)['hex']==before_bonus,'Another player must not stop the finisher reels'
 for _ in range(3):hold(2,'a');advance(60)
 assert cmd('read_ram',addr=0x29,len=3)['hex']=='000000','The actual finisher must stop all three native reels'
 wait_for(lambda:world()['ready'] and all(a['level']==args.stage+1 for a in world()['actors']),1800,'native next-stage campaign entry')
 observed['next_stage']=world()
 assert all(not a['fallen'] for a in observed['next_stage']['actors']),observed['next_stage']
 assert [a['character'] for a in observed['next_stage']['actors']]==[0,3,2,1]
 (out/'passed.json').write_text(json.dumps({'passed':True,'stage':args.stage,'encounter':label,'binary_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),'forced':observed['forced'],'scope':'authored encounter, native death/collection/exit, finisher bonus and whole-team next-stage revival'},indent=2))
 print('PASS',stage_name,label,'native encounter/exit, P2 bonus and whole-team next-stage revival',flush=True)

# Title and native roster use real player-owned SDL action rows.
advance(180);hold(1,'start',4);advance(120)
for addr,val in ((0x4e7,args.stage),(0x531,args.stage),(0x635,args.stage//3)):
 cmd('write_ram',addr=addr,val=val)
cmd('write_ram',addr=SYMBOLS['SlotMachineCoins'],val=1)
for player in range(1,5):hold(player,'a',4);advance(80)
wait_for(lambda:world()['ready'],1800,'native campaign entry')
w=world();observed['spawn']=w
assert all(a['level']==args.stage for a in w['actors']),w
assert [a['character'] for a in w['actors']]==[0,3,2,1],w
for player in range(1,5):cmd('smb2_coop_actor',player=player,invulnerability=255)

# Read the real boss placement, including its authored page, from the pinned
# disassembly. A forced room/position reaches the encounter without playing it.
stage_name=f'{args.stage//3+1}-{args.stage%3+1}'
folder=ROOT/'disasm/smb2/src/levels'/str(args.stage//3+1)/stage_name
table=(ROOT/'disasm/smb2/src/levels/level-data-pointers.asm').read_text().split('LevelDataPointersHi:')[0]
group=re.search(r'; Level '+re.escape(stage_name)+r'\s*\n(.*?)(?=\s*; Level|\Z)',table,re.S)[1]
area_pointers=re.findall(r'\.db <(LevelData_\w+)',group)
if args.stage not in (2,5,8,11,14,17):
 gate=args.stage==19
 hawk_key='HawkmouthBoss' if gate else 'HawkmouthLeft'
 placements={}
 for area,target in enumerate(area_pointers):
  if target!=f'LevelData_{stage_name.replace("-","_")}_Area{area}':continue
  source=folder/f'{stage_name}-area{area}-enemies.asm'
  if not source.is_file():continue
  horizontal='LevelDirection_Horizontal' in (folder/f'{stage_name}-area{area}.asm').read_text()
  page=0;nodes={}
  for line in source.read_text().splitlines():
   m=re.search(r'; Page ([0-9A-F]+)',line)
   if m:page=int(m[1],16)
   m=re.search(r'enemy \$([0-9A-F]+), \$([0-9A-F]+), Enemy_(Birdo|CrystalBall|HawkmouthLeft|HawkmouthBoss)',line)
   if m:nodes[m[3]]=(int(m[1],16)*16+(page*256 if horizontal else 0),int(m[2],16)*16+(0 if horizontal else page*240))
  if 'CrystalBall' in nodes and hawk_key in nodes:placements[area]=nodes
 assert len(placements)==1,placements
 area,nodes=next(iter(placements.items()));anchor=nodes.get('Birdo',nodes['CrystalBall'])
 exit_horizontal='LevelDirection_Horizontal' in (folder/f'{stage_name}-area{area}.asm').read_text()
 observed['authored_exit']={'area':area,'placements':nodes,'horizontal':exit_horizontal}
 cmd('smb2_coop_actor',player=2,area=area,x=max(16,anchor[0]-64),y=anchor[1],invulnerability=255)
 room=world()['actors'][1]['room']
 cmd('smb2_coop_actor',player=4,state=7)
 if 'Birdo' in nodes:
  birdo=wait_for(lambda:next((o for o in objects(room) if o['type']==0x1c and o['state']==1),None),180,'authored Birdo activation')
  observed['birdo']=birdo
  cmd('menu',**{'open':True})
  cmd('smb2_coop_object',room=room,slot=birdo['slot'],health=255,damage=True)
  save('birdo-defeat-pending');cmd('menu',**{'open':False})
  advance(120)
 observed['forced']={'Birdo_damage':'Birdo' in nodes,'individual_dying_state':True,'crystal_pickup_forced':False,'completion_flags_set':False}
 # The crystal uses the original B-button lift/consume handler, including
 # crystals which start attached to Birdo. Never set the mouth-open flag.
 cx,cy=nodes['CrystalBall']
 cmd('smb2_coop_actor',player=2,x=cx,y=cy-48,state=0,invulnerability=255)
 crystal=wait_for(lambda:next((o for o in objects(room) if o['type']==0x44 and o['state']==1),None),180,'authored crystal activation')
 advance(32)
 crystal=next(o for o in objects(room) if o['type']==0x44 and o['state']==1)
 observed['crystal_before']=crystal
 cmd('menu',**{'open':True})
 cmd('smb2_coop_actor',player=2,x=crystal['x'],y=crystal['y']-32,state=0,invulnerability=255)
 save('crystal-pickup-pending');cmd('menu',**{'open':False})
 advance(4);hold(2,'b',8)
 wait_for(lambda:room_byte(room,SYMBOLS['CrystalAndHawkmouthOpenSize'])>0,180,'native B crystal collection')
 observed['crystal_collected']=objects(room)
 assert not any(o['type']==0x44 and o['state']==1 for o in observed['crystal_collected'])
 hx,hy=nodes[hawk_key]
 cmd('smb2_coop_actor',player=2,x=max(16,hx-64),y=hy,state=0,invulnerability=255)
 hawk=wait_for(lambda:next((o for o in objects(room) if o['type']==(0x2d if gate else 0x43) and o['state']==1),None),180,'authored exit Hawkmouth activation')
 if gate:
  cmd('menu',**{'open':True})
  cmd('smb2_coop_object',room=room,slot=hawk['slot'],health=0)
  observed['forced']['Hawkmouth_boss_health']=0
  save('hawk-boss-phase-pending');cmd('menu',**{'open':False})
  # Crystal collection starts a native stun interval. Defeat is processed only
  # after that interval, then the boss animates its mouth to the entry phase.
  # Do not position the player using a moving boss's earlier coordinates.
  hawk=wait_for(lambda:next((o for o in objects(room) if o['slot']==hawk['slot'] and o['phase']==0x30),None),360,'native Hawkmouth boss opening after stun and defeat')
  observed['hawk_boss_open']=hawk
 # Native Hawkmouth pauses its opening animation while any part is offscreen.
 # Approach it after collection before requiring the fully open native mouth.
 if not gate:wait_for(lambda:room_byte(room,SYMBOLS['CrystalAndHawkmouthOpenSize'])==0x30,240,'native Hawkmouth opening after approach')
 wait_for(lambda:world()['actors'][3]['fallen'],360,'native individual fall')
 cmd('menu',**{'open':True})
 # This boss's native entry hitbox is narrower than the ordinary exit mouth.
 cmd('smb2_coop_actor',player=2,x=hawk['x']+(0 if gate else 8),y=hawk['y']+16,state=0,invulnerability=255)
 save('hawk-entry-pending');cmd('menu',**{'open':False})
 if gate:
  wait_for(lambda:world()['actors'][1]['area']==5,360,'native Hawkmouth boss passage to Wart')
  observed['first_gate_passage']=world()
  assert not observed['first_gate_passage']['progressing'],observed['first_gate_passage']
  assert all(observed['first_gate_passage']['actors'][p]['room']==observed['spawn']['actors'][p]['room'] for p in (0,2,3)),observed['first_gate_passage']
  save('hawk-boss-first-passage')
  assert cmd('smb2_coop_objects',room=room)['hawkmouth_cleared']==1
  hawk=next(o for o in objects(room) if o['type']==0x2d and o['state']==1)
  observed['cached_hawk']=hawk
  cmd('menu',**{'open':True})
  cmd('smb2_coop_actor',player=3,area=area,x=hawk['x'],y=hawk['y']+16,state=0,invulnerability=255)
  assert not any(o['type']==0x44 and o['state']==1 for o in objects(room)),'The shared crystal must stay consumed'
  save('hawk-boss-cached-passage-pending')
  cmd('load_state',path=str(out/'hawk-boss-cached-passage-pending.cycstate'))
  assert cmd('smb2_coop_objects',room=room)['hawkmouth_cleared']==1,'Cleared passage must survive current-build load'
  cmd('menu',**{'open':False})
  wait_for(lambda:world()['actors'][2]['area']==5,360,'cached defeated Hawkmouth boss passage for another player')
  observed['second_gate_passage']=world()
  assert not observed['second_gate_passage']['progressing'] and observed['second_gate_passage']['actors'][1]['room']==observed['second_gate_passage']['actors'][2]['room'],observed['second_gate_passage']
  (out/'passed.json').write_text(json.dumps({'passed':True,'stage':19,'forced_boss_health':0,'scope':'actual native crystal collection, boss phase, first independent Wart passage and cached passage without a second fight'},indent=2))
  print('PASS native Hawkmouth boss phase, independent Wart passage and shared cleared gate reuse',flush=True)
  close();atexit.unregister(close);raise SystemExit(0)
 finish_stage('Birdo/crystal/Hawkmouth' if 'Birdo' in nodes else 'crystal/Hawkmouth')
 close();atexit.unregister(close);raise SystemExit(0)
boss_types={'Mouser':0x1d,'Tryclyde':0x1f,'Fryguy':0x2a,'Clawgrip':0x21}
spawn=None
for source in sorted(folder.glob('*-enemies.asm')):
 area=int(re.search(r'-area(\d+)-',source.name)[1]);page=0
 if area>=len(area_pointers) or area_pointers[area]!=f'LevelData_{stage_name.replace("-","_")}_Area{area}':continue
 header=(folder/(source.name.replace('-enemies',''))).read_text()
 horizontal='LevelDirection_Horizontal' in header
 for line in source.read_text().splitlines():
  m=re.search(r'; Page (\d+)',line)
  if m:page=int(m[1])
  m=re.search(r'enemy \$([0-9A-F]+), \$([0-9A-F]+), Enemy_Boss(Mouser|Tryclyde|Fryguy|Clawgrip)',line)
  if m:
   spawn=(int(m[1],16)*16+(page*256 if horizontal else 0),int(m[2],16)*16+(0 if horizontal else page*240))
   boss_name=m[3];boss_type=boss_types[boss_name];boss_area=area
assert spawn
observed['authored_boss']={'stage':stage_name,'area':boss_area,'name':boss_name,'position':spawn}
cmd('smb2_coop_actor',player=2,area=boss_area,x=max(16,spawn[0]-64),y=spawn[1],invulnerability=255)
w=world();room=w['actors'][1]['room'];observed['separate']=w
assert w['actors'][0]['room']!=room and w['actors'][1]['area']==boss_area,w
boss=wait_for(lambda:next((o for o in objects(room) if o['type']==boss_type and o['state']==1),None),180,'authored boss activation')
observed['boss_before']=boss;advance(60)
later=next(o for o in objects(room) if o['slot']==boss['slot'])
assert later['updates']>boss['updates'] and later['health']>0,later
audio=cmd('smb2_coop_audio');observed['boss_audio']=audio
assert not audio['failures'] and audio['rooms']>=2,audio
assert next(v for v in audio['voices'] if v['room']==(args.stage<<8|room))['music']==8,audio
save('boss-live')
# The original dying handler calls LoseALife while screen Y is $0200-$02FF.
# Force its state at the actual position, then let native physics cross that
# band. Teleporting past it would skip the very handler this check qualifies.
cmd('smb2_coop_actor',player=4,state=7)

# Force only the damage/health prerequisite, then let original phase, death,
# BossBeaten and terrain-door handlers run. This does not establish ordinary
# attack/hit registration. Fryguy must split and extinguish all four flames.
if boss_name=='Fryguy':
 cmd('menu',**{'open':True})
 cmd('smb2_coop_object',room=room,slot=boss['slot'],health=1)
 save('fryguy-phase-pending')
 cmd('menu',**{'open':False})
 def split_flames():
  flames=[o for o in objects(room) if o['type']==0x2b and o['state']==1]
  return flames if len(flames)==4 else None
 flames=wait_for(split_flames,120,'native Fryguy split phase')
 observed['native_split_flames']=flames
 cmd('menu',**{'open':True})
 save('fryguy-split-pending')
 for flame in flames:cmd('smb2_coop_object',room=room,slot=flame['slot'],damage=True)
else:
 cmd('menu',**{'open':True})
 cmd('smb2_coop_object',room=room,slot=boss['slot'],health=255,damage=True)
observed['forced']={'boss':boss_name,'damage_flag':True,'health':1 if boss_name=='Fryguy' else 255,'ordinary_combat':False}
save('boss-defeat-pending')
cmd('menu',**{'open':False})
def boss_door():
 terrain=bytes.fromhex(cmd('smb2_coop_room',room=room,addr=0x6000,len=2400)['hex'])
 tiles=[i for i,t in enumerate(terrain) if t==0x56]
 if not tiles:return None
 # The native boss handler draws a light stage-exit door into the room's
 # terrain. Its lower tile is the player's collision/Up entry point.
 tile=max(tiles)
 return {'tile':tile,'x':(tile//240)*256+(tile%16)*16,'y':((tile%240)//16)*16-16}
door=wait_for(boss_door,600,'native boss defeat and terrain door creation')
observed['boss_door']=door;observed['boss_beaten']=room_byte(room,SYMBOLS['BossBeaten'])
assert observed['boss_beaten'],observed
cmd('screenshot',layer='picture',path=str(out/'boss-door.png'))
wait_for(lambda:world()['actors'][3]['fallen'],360,'native individual fall below the room')
cmd('smb2_coop_actor',player=2,x=door['x'],y=door['y'],state=0,invulnerability=255)
advance(4);save('boss-door-pending');hold(2,'up')
finish_stage(boss_name)
close();atexit.unregister(close)
