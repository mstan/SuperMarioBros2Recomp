"""Continue the cycle opening regression through NES pause and saved replay."""
import argparse, csv, json, os, subprocess
from pathlib import Path

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ('exe','rom','out'):ap.add_argument('--'+key,required=True,type=Path)
    ap.add_argument('--baseline',type=Path,help='Optional existing verified quiet playtest states at frame 2257')
    args=ap.parse_args();out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
    route=out/'route.txt';route.write_text('2258 -\n2270 START\n2272 -\n2400 START\n2402 -\n')
    si=None
    if hasattr(subprocess,'STARTUPINFO'):
        si=subprocess.STARTUPINFO();si.dwFlags|=subprocess.STARTF_USESHOWWINDOW;si.wShowWindow=0
    cases=[('stock','stock',[]),('16-edges','widescreen',['--widescreen','16:9','--widescreen-camera','room-edges']),('32-edges','wide32',['--widescreen','32:9','--widescreen-camera','room-edges'])]
    results=[]
    for tag,state_tag,options in cases:
        source=args.baseline.resolve()/('playtest-'+state_tag+'.cycstate') if args.baseline else out/(tag+'-quiet.cycstate')
        if not args.baseline:
            from cycle_probe import ROUTE
            cold_route=out/'opening-route.txt';cold_route.write_text(ROUTE)
            with (out/(tag+'-quiet.log')).open('w') as log:
                p=subprocess.run([str(args.exe.resolve()),str(args.rom.resolve()),'--no-save','--frames','2258',
                                  '--input',str(cold_route),'--save-state',f'2257:{source}',*options],cwd=out,
                                 stdout=log,stderr=subprocess.STDOUT,startupinfo=si,
                                 creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=180)
            assert p.returncode==0,(tag,'quiet startup fixture')
        def run(mode,load):
            name=tag+'-'+mode
            command=[str(args.exe.resolve()),str(args.rom.resolve()),'--no-save','--load-state',str(load),
                     '--frames','2610','--input',str(route),'--hash-out',str(out/(name+'.hash')),
                     '--present-out',str(out/(name+'.png')),'--mem-frame','2379','--mem-out',str(out/(name+'.mem')),
                     '--save-state',f'2399:{out/(name+"-paused.cycstate")}',
                     '--save-state',f'2609:{out/(name+"-final.cycstate")}',
                     '--smb2-frame-stats',str(out/(name+'.csv')),*options]
            if mode=='interp':command+=['--interp-only']
            with (out/(name+'.log')).open('w') as log:
                p=subprocess.run(command,cwd=out,stdout=log,stderr=subprocess.STDOUT,startupinfo=si,
                                 creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=180,
                                 env=dict(os.environ,NESRECOMP_NO_LAUNCHER='1'))
            assert p.returncode==0,(name,(out/(name+'.log')).read_text(errors='replace')[-2500:])
            return name
        run('native',source);run('interp',source)
        for suffix in ('.hash','.png','.mem','-paused.cycstate','-final.cycstate','.csv'):
            assert (out/(tag+'-native'+suffix)).read_bytes()==(out/(tag+'-interp'+suffix)).read_bytes(),(tag,suffix)
        ram=bytearray(2048)
        for line in (out/(tag+'-native.mem')).read_text().splitlines():
            if line.startswith('ram '):a,v=line[4:].split(':');data=bytes.fromhex(v);ram[int(a,16):int(a,16)+len(data)]=data
        assert ram[0x100]==0x41,(tag,'NES pause card was not entered')
        records=list(csv.DictReader((out/(tag+'-native.csv')).open()))
        paused=[r for r in records if 2310<=int(r['frame'])<=2399]
        assert paused and all(int(r['terrain_samples'])==0 for r in paused),(tag,'pause rendering did not fall back')
        assert len({r['resident_updates'] for r in paused})==1,(tag,'distant enemies updated while paused')
        assert all(int(r['mod_failures'])==0 for r in records)
        run('replay',out/(tag+'-native-paused.cycstate'))
        assert (out/(tag+'-replay.hash')).read_text().splitlines()==(out/(tag+'-native.hash')).read_text().splitlines()[-210:]
        for suffix in ('.png','-final.cycstate'):
            assert (out/(tag+'-replay'+suffix)).read_bytes()==(out/(tag+'-native'+suffix)).read_bytes(),(tag,'paused replay',suffix)
        results.append(dict(case=tag,frames=352,paused_frame=2379,replay_frames=210,residents_frozen=True))
        print(tag,'NES pause fallback, frozen residents, native/interpreter and paused replay passed',flush=True)
    (out/'results.json').write_text(json.dumps(results,indent=2))

if __name__=='__main__':main()
