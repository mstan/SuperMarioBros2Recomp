"""Finite UDP peers, native selection, personal cameras and rollback.

All profiles, inputs and captures live under --out. No elapsed-time kills,
desktop automation, owner settings or native save files are used.
"""
import os,json,socket,subprocess,time,atexit,struct,hashlib,shutil,re,argparse
from pathlib import Path
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--exe',type=Path,required=True)
parser.add_argument('--rom',type=Path,required=True)
parser.add_argument('--out',type=Path,required=True)
parser.add_argument('--players',type=int,choices=(2,3,4),default=4)
parser.add_argument('--stress',action='store_true',help='Add receive latency/jitter and force guest-visible corrections on peer 2')
parser.add_argument('--guest-players',type=int,choices=(1,2,3,4),help='Give guests a different initial party size and require adoption of the host setting')
args=parser.parse_args()
exe=args.exe.resolve();rom=args.rom.resolve();count=args.players;stress=args.stress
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
atexit.register(preserve)
for slot in range(count):
 d=out/f"peer{slot+1}";d.mkdir()
 timeline=d/"pad.input"
 rows=[(0,0),(300+80*slot,0x80),(302+80*slot,0),(1300+slot*20,0x80 if slot==2 else 1 if slot%2==0 else 2),(1340+slot*20,0)]
 if slot==0:rows.extend([(180,0x10),(182,0)])
 timeline.write_text("".join(f"{t} {b:02x} 0"+chr(10) for t,b in sorted(rows)))
 (d/"config.ini").write_text(chr(10).join(["[Audio]","Enabled=1","Volume=0","[Video]","Fullscreen=0",""]))
 shutil.copytree(exe.parent/"mods/packages",d/"mods/packages")
 env={k:v for k,v in os.environ.items() if not k.startswith(("NES_NET_","NES_RB_","RNET_SIM_","RNET_RB_"))}
 env.update(NESRECOMP_NO_LAUNCHER="1",SDL_VIDEODRIVER="dummy",SDL_AUDIODRIVER="dummy",NESRECOMP_REPLAY_DIR=str(d/"diagnostics"),
  NES_NETPLAY="1",NES_NET_SLOT=str(slot),NES_NET_SLOTS=str(count),NES_NET_BIND=f"127.0.0.1:{base[slot]}",
  NES_NET_PEER="" if slot==0 else f"127.0.0.1:{base[0]}",NES_NET_TRANSPORT="lan",NES_NET_SESSION_ID="211717",
  NES_NET_DELAY="2",NES_NET_MODE="rollback",NES_NET_MATCH_TICKS="1800",NES_NET_TEST_INPUT=str(timeline),
  NES_NET_FINAL_STATE=str(d/"final.cycstate"),NES_RB_FORCE_MISPREDICT="0",NES_RB_FORCE_FORK="0",NES_RB_FORCE_BOOT_FORK="0")
 if stress:env.update(NES_RB_FORCE_MISPREDICT="45" if slot==1 else "0",RNET_SIM_LATENCY_MS="10",RNET_SIM_JITTER_MS="2")
 log=(d/"run.log").open("w")
 configured=count if slot==0 or args.guest_players is None else args.guest_players
 p=subprocess.Popen([str(exe),str(rom),"--coop-players",str(configured),"--hidden","--no-save","--config",str(d/"config.ini"),
  "--mods-root",str(d/"mods"),"--tcp",str(tcp[slot]),"--uncapped","--exit-after","2000","--widescreen","16:9"],cwd=d,env=env,stdout=log,stderr=subprocess.STDOUT,
  creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
 jobs.append(dict(slot=slot,p=p,dir=d,log=log))
 print("test-owned peer",slot+1,"PID",p.pid,flush=True)
 (out/"processes.json").write_text(json.dumps([{"slot":q["slot"],"pid":q["p"].pid,"tcp":tcp[q["slot"]]} for q in jobs],indent=2))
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
  if state["frame"]>=1500:
   w=request(peer,"smb2_coop_world");observed[slot]={"state":state,"world":w}
   assert w["started"] and len(w["actors"])==count and not w["failures"],w
   assert [a["character"] for a in w["actors"]]==[0,3,2,1][:count],w
   request(peer,"screenshot",layer="picture",path=str(peer["dir"]/"view.png"))
   assert struct.unpack(">II",(peer["dir"]/"view.png").read_bytes()[16:24])==(320,240)
   print("peer",slot+1,"party",count,"and personal 4:3 view",flush=True)
 time.sleep(.01)
for peer in jobs:
 code=peer["p"].wait();peer["log"].close()
 text=(peer["dir"]/"run.log").read_text()
 assert code==0,(peer["slot"],code,text[-4000:])
 summary=re.findall(r'^NETPLAY_DRIVER (.+)$',text,re.M)[-1]
 counts=dict(re.findall(r'(\w+)=(\d+)',summary))
 assert int(counts['desyncs'])==0,summary
 if stress and peer['slot']==1:assert all(int(counts[k])>0 for k in ('episodes','resim_ticks','replays_changed')),summary
 assert "RB quiesced" in text or "quiesced=1" in text,text[-4000:]
assert len(observed)==count,observed
(out/"passed.json").write_text(json.dumps({"passed":True,"binary_sha256":hashlib.sha256(exe.read_bytes()).hexdigest(),"peers":count,"stress":stress},indent=2))
print("PASS native UDP session, independent pads and personal cameras",flush=True)
