"""Native menu input release and fresh controls for all four logical seats.

Load an ordinary current four-player stage checkpoint. Use only native menu
and SDL action commands, hidden/muted profiles and finite guest-frame work.
"""
import argparse,atexit,importlib.util,json,os,shutil,socket,struct,subprocess,time
from pathlib import Path
from smb2_coop_probe import mod_record

root=Path(__file__).resolve().parents[1]
ap=argparse.ArgumentParser(description=__doc__)
for name in ('exe','rom','out','checkpoint'):ap.add_argument('--'+name,type=Path,required=True)
args=ap.parse_args();exe=args.exe.resolve();out=args.out.resolve();checkpoint=args.checkpoint.resolve()
out.mkdir(exist_ok=False,parents=True);shutil.copytree(exe.parent/'mods/packages',out/'mods/packages')
(out/'config.ini').write_text('[Audio]\nEnabled=1\nVolume=0\n[Video]\nFullscreen=0\n')
with socket.socket() as reserve:reserve.bind(('127.0.0.1',0));port=reserve.getsockname()[1]
env={k:v for k,v in os.environ.items() if not k.startswith(('NES_NET_','NES_RB_','RNET_SIM_','RNET_RB_'))}
env.update(NESRECOMP_NO_LAUNCHER='1',SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy',NESRECOMP_REPLAY_DIR=str(out/'diagnostics'),NESRECOMP_REPLAY_SEGMENT_FRAMES='40')
log=(out/'run.log').open('w');no_window=getattr(subprocess,'CREATE_NO_WINDOW',0)
p=subprocess.Popen([str(exe),str(args.rom.resolve()),'--coop-players','4','--tcp',str(port),'--hidden','--no-save','--config',str(out/'config.ini'),'--mods-root',str(out/'mods'),'--exit-after','24000'],cwd=out,env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=no_window)
print('test-owned history PID',p.pid,flush=True)
while True:
 if p.poll() is not None:raise RuntimeError((out/'run.log').read_text())
 try:s=socket.create_connection(('127.0.0.1',port),timeout=.5);break
 except (ConnectionRefusedError,socket.timeout):time.sleep(.01)
s.settimeout(None);stream=s.makefile('rwb',buffering=0);seq=0;observed={}
def cmd(command,**kw):
 global seq
 seq+=1;stream.write((json.dumps(dict(id=seq,cmd=command,**kw))+'\n').encode())
 raw=stream.readline()
 if not raw:raise RuntimeError('Owned history game closed TCP')
 r=json.loads(raw);assert r.get('ok'),r;return r
def close():
 (out/'observed.json').write_text(json.dumps(observed,indent=2))
 if p.poll() is None:
  try:cmd('quit')
  except (OSError,RuntimeError,ValueError,AssertionError) as e:print('Owned history game quit failed',p.pid,e,flush=True);return
 p.wait();log.close()
atexit.register(close)
def state():return cmd('state')
def world():
 w=cmd('smb2_coop_world');assert not w['failures'],w;return w
def advance(n):
 target=state()['frame']+n
 while state()['frame']<target:time.sleep(.001)
def until(predicate):
 while True:
  value=predicate()
  if value:return value
  if p.poll() is not None:raise RuntimeError('Owned history game exited')
  time.sleep(.001)

cmd('menu',**{'open':True});cmd('load_state',path=str(checkpoint))
observed['loaded']=world()
assert len(observed['loaded']['actors'])==4 and all(not a['fallen'] for a in observed['loaded']['actors'])
for player in range(1,5):cmd('action',name='right',player=player,frames=600)
cmd('menu',**{'open':False});advance(16)
observed['all_held']=world()
assert [a['buttons'] for a in observed['all_held']['actors']]==[0]*4,observed['all_held']
for player in (1,2):cmd('action',name='right',player=player,frames=1)
advance(8);observed['last_two_held']=world()
assert [a['buttons'] for a in observed['last_two_held']['actors']]==[0]*4,observed['last_two_held']
for player in (3,4):cmd('action',name='right',player=player,frames=1)
advance(4)
for player in range(1,5):
 cmd('action',name='right',player=player,frames=120);advance(8)
 w=world();observed['fresh_'+str(player)]=w
 assert [a['buttons'] for a in w['actors']]==[int(p==player) for p in range(1,5)],w
 cmd('action',name='right',player=player,frames=1);advance(4)
close();atexit.unregister(close)
tool=root/'nesrecomp/tools/cyc/replay_diagnostic.py'
with (out/'replay.log').open('w') as f:
 result=subprocess.run([os.sys.executable,str(tool),str(out/'diagnostics'),'--exe',str(exe),'--rom',str(args.rom.resolve()),'--work-dir',str(out/'playback')],cwd=root,stdout=f,stderr=subprocess.STDOUT,env=env,creationflags=no_window)
assert result.returncode==0,(out/'replay.log').read_text()
(out/'passed.json').write_text(json.dumps({'passed':True,'scope':'native menu release for all four logical seats, continued hold on seats3/4, fresh input isolation and actual recorded replay'},indent=2))
print('PASS native four-seat menu release, fresh input isolation and exact diagnostic replay',flush=True)
