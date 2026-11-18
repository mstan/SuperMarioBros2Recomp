"""Native UDP/lobby ICE peers, selection, personal cameras and rollback.

All profiles, inputs and captures live under --out. No elapsed-time kills,
desktop automation, owner settings or native save files are used.
"""
import os,json,socket,subprocess,time,atexit,struct,hashlib,shutil,re,argparse,secrets
from pathlib import Path
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--exe',type=Path,required=True)
parser.add_argument('--rom',type=Path,required=True)
parser.add_argument('--out',type=Path,required=True)
parser.add_argument('--players',type=int,choices=(2,3,4),default=4)
parser.add_argument('--local-players',help='Local humans per physical peer, e.g. 2,2 or 3,1 (total must equal --players)')
parser.add_argument('--saved-players',action='store_true',help='Read party and local counts from the visible co-op mod saved choices instead of CLI/environment')
parser.add_argument('--vanilla',action='store_true',help='Check the existing input-v2 path with the original single-player campaign and two peers')
parser.add_argument('--host-controls',action='store_true',help='Use the SDL host action rows through game TCP instead of the wire-tick input fixture')
parser.add_argument('--stress',action='store_true',help='Add receive latency/jitter and force guest-visible corrections on peer 2')
parser.add_argument('--guest-players',type=int,choices=(1,2,3,4),help='Give guests a different initial party size and require adoption of the host setting')
parser.add_argument('--fixture',type=Path,help='Start a fixture-enabled QA target from one current-build shared-world checkpoint')
parser.add_argument('--distinct-music',action='store_true',help='Require different native first-local-room songs across fixture peers')
parser.add_argument('--campaign',action='store_true',help='With a pending P2 exit fixture: finish native bonus and require whole-team next-stage entry through rollback')
parser.add_argument('--widescreen',choices=('default','off','16:9'),default='16:9',help='Match the prepared checkpoint setting; default omits the CLI override')
parser.add_argument('--lobby-url',help='Use shared native lobby callbacks and waiting-room ICE handover at this server URL')
parser.add_argument('--lobby-rounds',type=int,choices=(1,2),default=1,help='Qualify a same-process SDL rematch through the native lobby')
args=parser.parse_args()
assert args.lobby_rounds==1 or args.lobby_url,'Rematches require the native lobby'
exe=args.exe.resolve();rom=args.rom.resolve();party=args.players;stress=args.stress
binary_sha=hashlib.sha256(exe.read_bytes()).hexdigest()
lobby_name='SMB2 qualification '+secrets.token_hex(5);lobby_password=secrets.token_hex(12)
fixture=args.fixture.resolve() if args.fixture else None
frame_base=struct.unpack_from('<I',fixture.read_bytes(),28)[0] if fixture else 0
assert not args.distinct_music or fixture,'Distinct-room music needs a prepared fixture'
assert not args.campaign or fixture,'Campaign rollback needs a prepared native exit fixture'
if args.campaign:
 from smb2_coop_probe import mod_record
 expected_level=mod_record(fixture.read_bytes(),b'super-mario-bros-2.coop.world')[1][15]+1
groups=[int(v) for v in args.local_players.split(',')] if args.local_players else [1]*party
assert len(groups)>=2 and all(1<=n<=3 for n in groups) and sum(groups)==party,groups
count=len(groups)
if args.vanilla:assert groups==[1,1] and not args.saved_players and args.guest_players is None
assert not (fixture and args.vanilla),'A co-op world fixture requires co-op mode'
out=args.out.resolve();out.mkdir(parents=True,exist_ok=False)
base=[]
for _ in range(count):
 s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.bind(("127.0.0.1",0));base.append(s.getsockname()[1]);s.close()
tcp=[]
for _ in range(count):
 s=socket.socket();s.bind(("127.0.0.1",0));tcp.append(s.getsockname()[1]);s.close()
jobs=[];observed={};seq=0
def request(peer,cmd,**kw):
 global seq
 seq+=1;f=peer["stream"];f.write((json.dumps(dict(id=seq,cmd=cmd,**kw))+chr(10)).encode())
 raw=f.readline()
 if not raw:raise RuntimeError(f'Peer {peer["slot"]} closed TCP')
 reply=json.loads(raw);assert reply.get("ok"),reply;return reply
def preserve():
 (out/"observed.json").write_text(json.dumps(observed,indent=2))
 for peer in jobs:
  p=peer["p"]
  if p.poll() is None and "stream" in peer:
   try:request(peer,"quit")
   except (OSError,AssertionError,RuntimeError,ValueError) as e:print("Owned peer still live",p.pid,str(e),flush=True)
  elif p.poll() is None:
   p.terminate();p.wait() # failed prelaunch; this Popen owns this isolated peer
atexit.register(preserve)
for slot in range(count):
 d=out/f"peer{slot+1}";d.mkdir()
 timeline=d/"pad.input"
 first=sum(groups[:slot]);events={0:[]}
 for local in range(groups[slot]):
  seat=first+local
  movement=[(1300+20*seat,0x80 if seat==2 else 1 if seat%2==0 else 2),(1340+20*seat,0)]
  if args.campaign and seat==1:movement=[(t+dt,b) for t in (300,380,460) for dt,b in ((0,0x80),(2,0))]+movement
  for t,b in ([] if fixture else [(300+80*seat,0x80),(302+80*seat,0)])+movement:
   events.setdefault(t,[]).append((local,b))
 if slot==0 and not fixture:
  events[180]=[(0,0x10)];events[182]=[(0,0)]
 pads=[0]*groups[slot];lines=[]
 for t,changes in sorted(events.items()):
  for local,b in changes:pads[local]=b
  lines.append(str(t)+' '+ ' '.join(f'{b:02x} 0' for b in pads)+chr(10))
 timeline.write_text(''.join(lines))
 (d/"config.ini").write_text(chr(10).join(["[Audio]","Enabled=1","Volume=0","[Video]","Fullscreen=0",""]))
 shutil.copytree(exe.parent/"mods/packages",d/"mods/packages")
 env={k:v for k,v in os.environ.items() if not k.startswith(("NES_NET_","NES_RB_","NES_LOBBY_","RNET_"))}
 env.update(NESRECOMP_NO_LAUNCHER="1",SDL_VIDEODRIVER="dummy",SDL_AUDIODRIVER="dummy",NESRECOMP_REPLAY_DIR=str(d/"diagnostics"),
  NES_NETPLAY="1",NES_NET_SLOT=str(slot),NES_NET_SLOTS=str(count),NES_NET_BIND=f"127.0.0.1:{base[slot]}",
  NES_NET_PEER="" if slot==0 else f"127.0.0.1:{base[0]}",NES_NET_TRANSPORT="lan",NES_NET_SESSION_ID="211717",
  NES_NET_LOCAL_PLAYERS=str(groups[slot]),NES_NET_DELAY="2",NES_NET_MODE="rollback",NES_NET_MATCH_TICKS="1800",NES_NET_TEST_INPUT=str(timeline),
  NES_NET_FINAL_STATE=str(d/"final.cycstate"),NES_NET_SHOT_TICK="1700",NES_RB_FORCE_MISPREDICT="0",NES_RB_FORCE_FORK="0",NES_RB_FORCE_BOOT_FORK="0")
 if args.host_controls:env.pop('NES_NET_TEST_INPUT')
 if args.lobby_url:
  for name in ('NES_NETPLAY','NES_NET_SLOT','NES_NET_SLOTS','NES_NET_BIND','NES_NET_PEER','NES_NET_TRANSPORT','NES_NET_SESSION_ID'):env.pop(name,None)
  env.update(NES_LOBBY_SELFTEST='host' if slot==0 else 'guest',NES_LOBBY_SELFTEST_WINDOW='1',
   NES_LOBBY_SELFTEST_ROUNDS=str(args.lobby_rounds),NES_LOBBY_SELFTEST_LOBBY=lobby_name,NES_LOBBY_SELFTEST_PASSWORD=lobby_password,
   NES_LOBBY_SELFTEST_SEATS=str(count),NES_LOBBY_SELFTEST_NAME='HostTest' if slot==0 else f'GuestTest{slot}',
   NES_LOBBY_SELFTEST_GUEST_BIND=f'127.0.0.1:{base[slot]}',RNET_LOBBY_URL=args.lobby_url,
   RNET_HOST_ICE_BIND='127.0.0.1',RNET_HOST_ICE_NO_STUN='1',RNET_HOST_RELAY_NO_ROUTER='1',
   RNET_HOST_RELAY_ENDPOINT=f'127.0.0.1:{base[0]}',NES_NET_CONNECT_TIMEOUT_MS='0')
 if fixture:env['NES_NET_TEST_BOOT']=str(fixture)
 if stress:env.update(NES_RB_FORCE_MISPREDICT="45" if slot==1 else "0",RNET_SIM_LATENCY_MS="10",RNET_SIM_JITTER_MS="2")
 log=(d/"run.log").open("w")
 configured=party if slot==0 or args.guest_players is None else args.guest_players
 if args.vanilla:configured=1
 flags=["--coop-players",str(configured)]
 if args.saved_players:
  assert configured>1,'Saved co-op mode requires at least two players'
  (d/'mods/state.toml').write_text('format_version = 1\n[[feature]]\npackage_id = "super-mario-bros-2.coop"\nid = "coop"\nenabled = true\n'
   f'[feature.values]\nplayers = "{configured}"\nlocal-players = "{groups[slot]}"\n')
  env.pop('NES_NET_LOCAL_PLAYERS');flags=[]
 peer_exe=exe
 if args.lobby_url:
  peer_exe=d/exe.name;shutil.copy2(exe,peer_exe)
  for dll in exe.parent.glob('*.dll'):shutil.copy2(dll,d/dll.name)
  assert hashlib.sha256(peer_exe.read_bytes()).hexdigest()==binary_sha,'Executable changed during qualification'
 p=subprocess.Popen([str(peer_exe),str(rom),*flags,"--hidden","--no-save","--config",str(d/"config.ini"),
  "--mods-root",str(d/"mods"),"--tcp",str(tcp[slot]),"--uncapped","--exit-after",str(frame_base+2000)]+
  ([] if args.widescreen=='default' else ["--widescreen",args.widescreen]),cwd=d,env=env,stdout=log,stderr=subprocess.STDOUT,
  creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
 actions=[] if fixture else [(300+80*(first+i),i+1,'a') for i in range(groups[slot])]
 if args.campaign:actions.extend((t,i+1,'a') for i in range(groups[slot]) if first+i==1 for t in (300,380,460))
 actions.extend((1300+20*(first+i),i+1,'right' if (first+i)%2==0 else 'left') for i in range(groups[slot]))
 if slot==0 and not fixture:actions.append((180,1,'start'))
 actions=[(t+frame_base,p,b) for t,p,b in actions]
 jobs.append(dict(slot=slot,p=p,dir=d,log=log,actions=sorted(actions)))
 print("test-owned peer",slot+1,"PID",p.pid,flush=True)
 (out/"processes.json").write_text(json.dumps([{"slot":q["slot"],"pid":q["p"].pid,"tcp":tcp[q["slot"]]} for q in jobs],indent=2))
 if args.lobby_url and slot:
  # Join in the advertised seat order so the finite pad scripts address the
  # seats assigned by the real server rather than racing other test guests.
  while '[lobby-selftest] guest joined ' not in (d/'run.log').read_text():
   assert p.poll() is None,(d/'run.log').read_text()
   time.sleep(.02)
for peer in jobs:
 while True:
  if peer["p"].poll() is not None:raise RuntimeError((peer["dir"]/"run.log").read_text())
  try:s=socket.create_connection(("127.0.0.1",tcp[peer["slot"]]),timeout=.5);break
  except (ConnectionRefusedError,socket.timeout):time.sleep(.02)
 s.settimeout(None);peer["stream"]=s.makefile("rwb",buffering=0)
while any(p["p"].poll() is None for p in jobs):
 for peer in jobs:
  slot=peer["slot"]
  if peer["p"].poll() is not None or slot in observed:continue
  try:state=request(peer,"state")
  except RuntimeError:
   if peer["p"].poll() is not None:continue
   raise
  if args.host_controls:
   while peer['actions'] and state['frame']>=peer['actions'][0][0]:
    tick,player,name=peer['actions'].pop(0)
    request(peer,'action',name=name,player=player,frames=120)
  if fixture and state['frame']>=frame_base+60 and 'early_audio' not in peer:
   w=request(peer,'smb2_coop_world');audio=request(peer,'smb2_coop_audio')
   local=w['actors'][sum(groups[:slot]):sum(groups[:slot+1])]
   assert not w['failures'] and not audio['failures'],(w,audio)
   if not args.campaign:
    assert audio['active'],audio
    assert audio['music_room']==(local[0]['level']<<8|local[0]['room']),audio
    assert audio['rooms']==len({(a['level'],a['room']) for a in local}),audio
   peer['early_audio']={'state':state,'world':w,'audio':audio}
  if args.campaign and state['frame']>=frame_base+120 and 'native_bonus_owner' not in peer:
   w=request(peer,'smb2_coop_world')
   assert w['progressing'] and w['finisher']==2 and not w['failures'],w
   peer['native_bonus_owner']=w
  if state["frame"]>=frame_base+1500:
   w=request(peer,"smb2_coop_world");observed[slot]={"state":state,"world":w}
   if fixture:observed[slot]['early_audio']=peer['early_audio']
   if args.campaign:
    observed[slot]['native_bonus_owner']=peer['native_bonus_owner']
    assert not w['progressing'] and all(a['level']==expected_level and not a['fallen'] for a in w['actors']),w
   if args.vanilla:
    assert not w['started'] and not w['actors'],w
    assert not request(peer,'smb2_coop_state')['enabled']
    assert int(request(peer,'read_ram',addr=0x4ae)['hex'],16),'Original stage not initialized'
    assert int(request(peer,'read_ram',addr=0x100)['hex'],16)&0x80,'Original gameplay not active'
   else:
    assert w["started"] and len(w["actors"])==party and not w["failures"],w
    assert [a["character"] for a in w["actors"]]==[0,3,2,1][:party],w
    audio=request(peer,'smb2_coop_audio');observed[slot]['audio']=audio
    local=w['actors'][sum(groups[:slot]):sum(groups[:slot+1])]
    assert audio['active'] and not audio['failures'] and audio['frames']>0,audio
    assert audio['music_room']==(local[0]['level']<<8|local[0]['room']),audio
    assert audio['rooms']==len({(a['level'],a['room']) for a in local}),audio
   request(peer,"screenshot",layer="picture",path=str(peer["dir"]/"view.png"))
   expected=(426 if args.widescreen=='16:9' else 256,240) if args.vanilla else (320 if groups[slot]==1 else 640,480 if groups[slot]==3 else 240)
   assert struct.unpack(">II",(peer["dir"]/"view.png").read_bytes()[16:24])==expected
   print("peer",slot+1,"party",party,"local players",groups[slot],"4:3 views",flush=True)
 time.sleep(.01)
digests=[]
for peer in jobs:
 code=peer["p"].wait();peer["log"].close()
 text=(peer["dir"]/"run.log").read_text()
 assert code==0,(peer["slot"],code,text[-4000:])
 if args.lobby_url:
  assert 'transport=ice' in text and 'after match 1 back in the room:' in text,text[-5000:]
 summaries=re.findall(r'^NETPLAY_DRIVER (.+)$',text,re.M)
 assert len(summaries)==args.lobby_rounds,(len(summaries),args.lobby_rounds)
 for summary in summaries:
  counts=dict(re.findall(r'(\w+)=(\d+)',summary))
  assert int(counts['desyncs'])==0,summary
  if stress and peer['slot']==1:assert all(int(counts[k])>0 for k in ('episodes','resim_ticks','replays_changed')),summary
 assert "RB quiesced" in text or "quiesced=1" in text,text[-4000:]
 rounds=[]
 for block in re.split(r'^NETPLAY_DRIVER .+$',text,flags=re.M)[:args.lobby_rounds]:
  shots=re.findall(r'^NET_TICK_DIGEST tick=1700 (?:live|replay) (.+)$',block,re.M)
  assert shots,'Missing settled tick digest'
  rounds.append(shots[-1])
 digests.append(rounds)
 if args.lobby_rounds>1 and not args.vanilla:
  from smb2_coop_probe import mod_record
  roster=mod_record((peer['dir']/'final.cycstate').read_bytes())[1]
  assert roster[1:5]==bytes((1,0,party,party)) and roster[15]==1,roster
  assert list(roster[7:7+party])==[0,3,2,1][:party],roster
assert len(observed)==count,observed
assert len({tuple(v) for v in digests})==1,digests
round_digests=digests[0]
digests=[v[-1] for v in digests]
if args.distinct_music:
 songs=[]
 for peer in jobs:
  a=peer['early_audio']['audio']
  voice=next(v for v in a['voices'] if v['room']==a['music_room'])
  assert voice['channels']==31,voice
  songs.append(voice['music'])
 assert len(set(songs))>1,('Expected distinct native room songs',songs)
(out/"passed.json").write_text(json.dumps({"passed":True,"binary_sha256":binary_sha,"peers":count,"logical_players":party,"local_players":groups,"saved_choices":args.saved_players,"vanilla":args.vanilla,"host_controls":args.host_controls,"stress":stress,"fixture_sha256":hashlib.sha256(fixture.read_bytes()).hexdigest() if fixture else None,"distinct_music":args.distinct_music,"campaign":args.campaign,"expected_level":expected_level if args.campaign else None,"widescreen":args.widescreen,"settled_digest":digests[0],"lobby":bool(args.lobby_url)},indent=2))
print("PASS native "+("lobby ICE" if args.lobby_url else "UDP")+" session, independent pads and personal cameras",flush=True)
if args.lobby_rounds>1:print('PASS same-process SDL rematch, native second roster and every round digest',round_digests,flush=True)
