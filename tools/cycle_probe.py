"""SMB2 USA cycle regression: real opening inputs and widescreen replay.

Writes evidence under --out and disables battery saves. Requires Pillow.
"""
import argparse, csv, json, os, subprocess
from pathlib import Path
from PIL import Image

ROUTE=('0 -\n480 START\n482 -\n662 A\n664 -\n1564 RIGHT\n2088 UP\n2108 -\n'
       '2258 RIGHT A\n2338 RIGHT\n2418 RIGHT A\n2498 RIGHT\n2578 -\n')

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ('exe','rom','out'):ap.add_argument('--'+name,required=True,type=Path)
    ap.add_argument('--interp',type=Path,help='Standalone original-machine cycle interpreter')
    args=ap.parse_args();out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
    exe=args.exe.resolve();rom=args.rom.resolve();route=out/'route.txt';route.write_text(ROUTE)
    startup=None
    if hasattr(subprocess,'STARTUPINFO'):
        startup=subprocess.STARTUPINFO();startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
    def run(name,options,mode='native',load=None,program=exe):
        command=[str(program),str(rom),'--no-save','--frames','3000','--input',str(route),
                 '--hash-out',str(out/(name+'.hash')),'--screenshot',str(out/(name+'-native.png'))]
        if program==exe:
            command+=['--present-out',str(out/(name+'.png')),
                      '--save-state',f'2699:{out/(name+"-middle.cycstate")}',
                      '--save-state',f'2999:{out/(name+"-final.cycstate")}',
                      '--smb2-frame-stats',str(out/(name+'.csv')),*options]
        if mode=='interp':command+=['--interp-only']
        if load:command+=['--load-state',str(load)]
        with (out/(name+'.log')).open('w') as log:
            p=subprocess.run(command,cwd=out,stdout=log,stderr=subprocess.STDOUT,startupinfo=startup,
                             creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=360,
                             env=dict(os.environ,NESRECOMP_NO_LAUNCHER='1'))
        if p.returncode:raise RuntimeError((out/(name+'.log')).read_text(errors='replace')[-4000:])
    cases=[('stock',[]),('32-native',['--widescreen','32:9','--widescreen-enemies','native']),
           ('16-viewport',['--widescreen','16:9']),
           ('32-edges',['--widescreen','32:9','--widescreen-camera','room-edges'])]
    results=[]
    for tag,options in cases:
        for mode in ('native','interp'):run(tag+'-'+mode,options,mode)
        for suffix in ('.hash','.png','-native.png','-middle.cycstate','-final.cycstate','.csv'):
            assert (out/(tag+'-native'+suffix)).read_bytes()==(out/(tag+'-interp'+suffix)).read_bytes(),(tag,suffix)
        records=list(csv.DictReader((out/(tag+'-native.csv')).open()))
        assert len(records)==3000 and not any(int(r['mod_failures']) for r in records),(tag,'isolated guest-call failure')
        # Static cards fall back to the original picture; compare terrain only
        # on frames where the custom renderer actually sampled the decoded map.
        terrain=[r for r in records if int(r['terrain_samples'])]
        if tag!='stock':assert terrain,(tag,'no custom gameplay rendered')
        if tag!='stock':assert int(records[-1]['latches'])>2000,(tag,'sprite packets did not latch at NMI')
        assert not any(int(r['terrain_errors']) for r in terrain),(tag,'native terrain coverage differs')
        run(tag+'-replay',options,load=out/(tag+'-native-middle.cycstate'))
        assert (out/(tag+'-replay.hash')).read_text().splitlines()==(out/(tag+'-native.hash')).read_text().splitlines()[-300:]
        for suffix in ('.png','-native.png','-final.cycstate'):
            assert (out/(tag+'-replay'+suffix)).read_bytes()==(out/(tag+'-native'+suffix)).read_bytes(),(tag,'replay',suffix)
        expected=256 if tag=='stock' else 426 if tag=='16-viewport' else 854
        assert Image.open(out/(tag+'-native.png')).size==(expected,240)
        results.append(dict(case=tag,frames=3000,replay=300,terrain_frames=len(terrain),
                            max_residents=max(int(r['residents']) for r in records),
                            extra_spawns=max(int(r['extra_spawns']) for r in records),
                            resident_updates=max(int(r['resident_updates']) for r in records)))
        print(tag,'native/interpreter and fresh replay exact; terrain/isolated calls pass',flush=True)
    assert (out/'stock-native.hash').read_bytes()==(out/'32-native-native.hash').read_bytes(),'presentation-only widescreen changed the machine'
    if args.interp:
        run('standalone',[],program=args.interp.resolve())
        assert (out/'standalone.hash').read_bytes()==(out/'stock-native.hash').read_bytes()
    (out/'results.json').write_text(json.dumps(results,indent=2))

if __name__=='__main__':main()
