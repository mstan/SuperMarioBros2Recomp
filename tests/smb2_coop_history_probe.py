"""Native rewind and recorded replay across prepared cooperative gameplay.

The checkpoint must be a current four-player Hawkmouth cached-passage fixture,
the authored rocket pickup fixture with --rocket, or a protected native
quicksand death checkpoint with --quicksand.
Use --star with a protected, collected fifth-cherry star checkpoint whose
remaining timer is at most32, to cover countdown/expiry within retained history.
By default it uses only native controls after loading. --qa-adjustments also
covers offline host edits. It verifies complete game mod records as well as
the recorder's original hardware hashes.
All windows, profiles and recordings are hidden, muted and test-owned.
"""
import argparse,atexit,importlib.util,json,os,shutil,socket,struct,subprocess,time
from pathlib import Path
from smb2_coop_probe import mod_record

root=Path(__file__).resolve().parents[1]
ap=argparse.ArgumentParser(description=__doc__)
for name in ('exe','rom','out','checkpoint'):ap.add_argument('--'+name,type=Path,required=True)
ap.add_argument('--qa-adjustments',action='store_true',help='Record offline actor/object changes and a regular RAM poke before rewinding')
ap.add_argument('--rocket',action='store_true',help='Rewind and replay native rocket pickup, travel and passenger release')
ap.add_argument('--quicksand',action='store_true',help='Rewind and replay native sinking/death with independent entry heights')
ap.add_argument('--quicksand-fast',action='store_true',help='Use an authored2-2 fast-quicksand entry checkpoint before native depth death')
ap.add_argument('--star',action='store_true',help='Rewind and replay native nonanchor star countdown and expiry')
args=ap.parse_args();exe=args.exe.resolve();out=args.out.resolve();checkpoint=args.checkpoint.resolve()
if args.quicksand_fast:args.quicksand=True
assert not (args.rocket and args.qa_adjustments),'Use the rocket case with native input only'
assert not (args.quicksand and (args.rocket or args.qa_adjustments)),'Use one native history scenario'
assert not (args.star and (args.quicksand or args.rocket or args.qa_adjustments)),'Use a separate native star history scenario'
out.mkdir(exist_ok=False,parents=True);shutil.copytree(exe.parent/'mods/packages',out/'mods/packages')
(out/'config.ini').write_text('[Audio]\nEnabled=1\nVolume=0\n[Video]\nFullscreen=0\n')
with socket.socket() as reserve:reserve.bind(('127.0.0.1',0));port=reserve.getsockname()[1]
env={k:v for k,v in os.environ.items() if not k.startswith(('NES_NET_','NES_RB_','RNET_SIM_','RNET_RB_'))}
env.update(NESRECOMP_NO_LAUNCHER='1',SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy',NESRECOMP_REPLAY_DIR=str(out/'diagnostics'),NESRECOMP_REPLAY_SEGMENT_FRAMES='40')
log=(out/'run.log').open('w');no_window=getattr(subprocess,'CREATE_NO_WINDOW',0)
p=subprocess.Popen([str(exe),str(args.rom.resolve()),'--coop-players','4','--coop-view','split','--tcp',str(port),'--hidden','--no-save','--config',str(out/'config.ini'),'--mods-root',str(out/'mods'),'--exit-after','24000'],cwd=out,env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=no_window)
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
base=state()['frame'];observed['loaded']=world()
if args.star:
 assert 0<observed['loaded']['links'][1]['star']<=32 and observed['loaded']['actors'][0]['room']==observed['loaded']['actors'][1]['room']
elif args.quicksand:
 a=observed['loaded']['actors']
 origins=(16,0) if args.quicksand_fast else (0,16)
 assert a[1]['level']==(4 if args.quicksand_fast else 3) and (a[1]['sand_origin'],a[2]['sand_origin'])==origins and a[1]['quicksand'] and a[2]['quicksand']
elif args.rocket:
 assert observed['loaded']['actors'][1]['level']==10 and observed['loaded']['actors'][1]['area']==2
else:
 assert observed['loaded']['actors'][2]['area']==4 and observed['loaded']['actors'][1]['area']==5

def native_passage():
 cmd('menu',**{'open':False})
 if args.star:advance(280)
 elif args.quicksand:advance(240)
 elif args.rocket:
  advance(8);cmd('action',player=2,name='b',frames=8)
  limit=state()['frame']+1000
  def arrived():
   w=world();a=w['actors'][1]
   assert state()['frame']<limit,('Rocket did not arrive during the finite native workload',w)
   return a['area']==3 and not a['rocket']
  until(arrived)
 else:advance(100)

native_passage();observed['first_passage']=world()
if args.star:
 assert observed['first_passage']['links'][1]['star']==0,observed['first_passage']
elif args.quicksand:
 assert all(a['state']==7 or a['fallen'] for a in observed['first_passage']['actors'][1:3]),observed['first_passage']
else:assert observed['first_passage']['actors'][1 if args.rocket else 2]['area']==(3 if args.rocket else 5)
if args.qa_adjustments:
 a=observed['first_passage']['actors'][1]
 cmd('smb2_coop_actor',player=2,x=a['x']+8,invulnerability=255);advance(44)
 object_room=observed['loaded']['actors'][2]['room']
 objects=cmd('smb2_coop_objects',room=object_room)['objects']
 obj=next(o for o in objects if o['state']==1)
 cmd('smb2_coop_object',room=object_room,slot=obj['slot'],stun=32);advance(44)
 tile=int(cmd('read_ram',addr=0x6001,len=1)['hex'],16)
 cmd('write_ram',addr=0x6001,val=tile^1);advance(8)
 observed['qa_adjustments']={'actor':2,'object_room':object_room,'object_slot':obj['slot'],'ram':0x6001}
cmd('action',name='rewind',frames=4)
until(lambda:state()['state_panel']=='rewind')
opened=state();observed['rewind_open']=opened
assert opened['rewind_enabled'] and opened['rewind_count']>8,opened
for _ in range(opened['rewind_count']):
 old=state()['rewind_frame']
 if old<=base+12:break
 cmd('key',name='Left',frames=1)
 until(lambda:state()['rewind_frame']<old)
else:raise AssertionError('Native rewind history did not retain the pre-passage scene')
observed['rewind_selection']=state()
assert base<=observed['rewind_selection']['rewind_frame']<=base+12
cmd('key',name='Return',frames=1);until(lambda:state()['state_panel']=='closed')
cmd('menu',**{'open':True})
observed['rewound']=world()
if args.star:
 assert observed['rewound']['links'][1]['star']>0,observed['rewound']
elif args.quicksand:
 a=observed['rewound']['actors'];assert a[1]['state']==a[2]['state']==0 and (a[1]['sand_origin'],a[2]['sand_origin'])==origins and a[1]['quicksand'] and a[2]['quicksand'],observed['rewound']
else:assert observed['rewound']['actors'][1 if args.rocket else 2]['area']==(2 if args.rocket else 4),observed['rewound']
cmd('save_state',path=str(out/'rewound.cycstate'))
native_passage();cmd('menu',**{'open':True})
observed['resumed']=world();a=observed['resumed']['actors']
if args.star:
 assert observed['resumed']['links'][1]['star']==0 and not observed['resumed']['progressing'] and observed['resumed']['lives']==observed['loaded']['lives'],observed['resumed']
elif args.quicksand:
 assert all(a[p]['state']==7 or a[p]['fallen'] for p in (1,2)) and all(not a[p]['fallen'] for p in (0,3)) and observed['resumed']['lives']==3 and not observed['resumed']['progressing'],observed['resumed']
elif args.rocket:
 assert a[1]['area']==3 and not a[1]['rocket'] and a[0]['area']==a[3]['area']==0 and not observed['resumed']['progressing'],observed['resumed']
else:
 assert a[1]['area']==a[2]['area']==5 and a[1]['room']==a[2]['room'] and a[0]['area']==0 and a[3]['fallen'],observed['resumed']
cmd('save_state',path=str(out/'resumed.cycstate'))
cmd('screenshot',layer='picture',path=str(out/'resumed.png'))
close();atexit.unregister(close)

# Replay the actual recorded segments, including the load and rewind splits.
tool=root/'nesrecomp/tools/cyc/replay_diagnostic.py'
with (out/'replay.log').open('w') as f:
 result=subprocess.run([os.sys.executable,str(tool),str(out/'diagnostics'),'--exe',str(exe),'--rom',str(args.rom.resolve()),'--host-arg=--coop-view','--host-arg=split','--work-dir',str(out/'playback')],cwd=root,stdout=f,stderr=subprocess.STDOUT,env=env,creationflags=no_window)
assert result.returncode==0,(out/'replay.log').read_text()
spec=importlib.util.spec_from_file_location('diagnostic_replay',tool);rd=importlib.util.module_from_spec(spec);spec.loader.exec_module(rd)
segments=[rd.Segment(x) for x in rd.find_segments(out/'diagnostics')]
assert any(x.header['WHY']=='save state loaded' for x in segments)
if args.qa_adjustments:
 assert sum(x.header['WHY']=='recording resumed' for x in segments)>=2
 assert any(x.pokes for x in segments),'Regular RAM pokes must retain their replay events'
work=out/'playback'
host_args=argparse.Namespace(exe=exe,rom=args.rom.resolve(),host_arg=['--coop-view','split'])
checked=0
for i,seg in enumerate(segments):
 # A rollover continues the same simulation. Explicit host adjustments start
 # from their new checkpoint; their preceding segment cannot recreate them.
 if i+1<len(segments) and segments[i+1].first_frame==seg.last_frame+1 and segments[i+1].header['WHY']=='segment length':
  reference=segments[i+1].state_path
 elif i==len(segments)-1:reference=out/'resumed.cycstate'
 else:continue
 end=struct.unpack_from('<I',reference.read_bytes(),28)[0]
 assert end==seg.last_frame+1,(end,seg.last_frame)
 name=f'complete-{seg.number:06d}.cycstate'
 command=rd.host_command(seg,host_args,work,end,['--input',f'segment-{seg.number:06d}.input','--save-state',f'{end-1}:{name}'])
 code,log_path=rd.run_host(command,work,f'complete-{seg.number:06d}.log')
 assert code==0,log_path.read_text()
 actual=(work/name).read_bytes();expected=reference.read_bytes()
 for record in (b'super-mario-bros-2.coop.state',b'super-mario-bros-2.coop.world'):
  assert mod_record(actual,record)[1]==mod_record(expected,record)[1],(seg.number,record)
 checked+=1
assert checked>=2,checked
observed['complete_replay_checkpoints']=checked
(out/'observed.json').write_text(json.dumps(observed,indent=2))
(out/'passed.json').write_text(json.dumps({'passed':True,'star':args.star,'rocket':args.rocket,'quicksand':args.quicksand,'qa_adjustments':args.qa_adjustments,'rewind_from':opened['frame'],'rewind_to':observed['rewind_selection']['rewind_frame'],'segments':len(segments),'replayed_frames':sum(s.completed for s in segments),'complete_world_checkpoints':checked},indent=2))
print('PASS native rewind across independent passage and exact recorded hardware/full-world replay',flush=True)
