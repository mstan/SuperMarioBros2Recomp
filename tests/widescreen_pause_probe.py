"""Compare native pause cards and guest state through Start/pause/save/unpause.

The before binary records the rendering regression without asserting its pixels.
All candidate camera/aspect modes must match the stock pause image exactly and
retain the same guest state as the prior build with extended loading enabled.
"""
import argparse
import json
from pathlib import Path
from PIL import Image
from widescreen_probe import Probe


def run(args,name,aspect='32:9',camera='room-edges',before=False):
    p=Probe(args.before if before else args.exe,args.rom,args.out/name,aspect,5490,
            extra=['--widescreen-camera',camera])
    try:
        p.cmd('load_state',path=args.fixture.as_posix());p.advance(1)
        p.advance(2,0x10)
        for i,frames in enumerate((1,5,20,17,15)):
            p.advance(frames)
            # The broken pre-fix renderer disagrees with the native PPU here.
            ram=p.ram();(p.out/f'pause{i}.ram').write_bytes(ram)
            p.cmd('screenshot',path=(p.out/f'pause{i}.png').as_posix())
            st=p.cmd('smb2_ws_state');(p.out/f'pause{i}.json').write_text(json.dumps(st))
            if i>1:
                assert ram[0x100]==0x41
                if not before:assert st['terrain_samples']==0,st
        state=p.out/'pause.sav';p.cmd('save_state',path=state.as_posix())
        updates=p.cmd('smb2_ws_state')['resident_updates']
        p.advance(30);assert p.cmd('smb2_ws_state')['resident_updates']==updates
        p.advance(2,0x10);p.advance(90);p.capture('unpaused')
        assert p.ram()[0x100]==0xc0
        p.cmd('load_state',path=state.as_posix());p.advance(30)
        p.advance(2,0x10);p.advance(90);p.capture('restored')
        assert (p.out/'unpaused.ram').read_bytes()==(p.out/'restored.ram').read_bytes()
        assert (p.out/'unpaused.png').read_bytes()==(p.out/'restored.png').read_bytes()
        p.cmd('quit');assert p.proc.wait(timeout=10)==0
        assert 'DISPATCH MISS' not in (p.out/'runner.log').read_text(errors='replace')
    finally:p.close()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ('exe','before','rom','fixture','out'):ap.add_argument('--'+key,type=Path,required=True)
    args=ap.parse_args();args.fixture=args.fixture.resolve();args.out=args.out.resolve()
    args.out.mkdir(parents=True,exist_ok=False)
    run(args,'before',before=True)
    run(args,'stock',aspect='off')
    for aspect in ('16:9','21:9','32:9'):
        for camera in ('center','room-edges'):
            name=aspect.replace(':','_')+'_'+camera;run(args,name,aspect,camera)
            for i in range(5):
                stock=Image.open(args.out/'stock'/f'pause{i}.png').convert('RGB')
                actual=Image.open(args.out/name/f'pause{i}.png').convert('RGB');x0=(actual.width-256)//2
                # During entry, old level sprites can still be present and
                # differ with extended spawning. Compare the actual pause card
                # once its static mode is active; check padding throughout.
                if (args.out/name/f'pause{i}.ram').read_bytes()[0x100]==0x41:
                    assert actual.crop((x0,0,x0+256,240)).tobytes()==stock.tobytes(),(name,i,'native pause image')
                assert actual.crop((0,0,x0,240)).getbbox() is None,(name,i,'left margin')
                assert actual.crop((x0+256,0,actual.width,240)).getbbox() is None,(name,i,'right margin')
                if aspect=='32:9' and camera=='room-edges':
                    assert (args.out/name/f'pause{i}.ram').read_bytes()==(args.out/'before'/f'pause{i}.ram').read_bytes()
            if aspect=='32:9' and camera=='room-edges':
                for ext in ('png','ram'):
                    assert (args.out/name/f'unpaused.{ext}').read_bytes()==(args.out/'before'/f'unpaused.{ext}').read_bytes()
    print('PASS stock pause pixels, centered margins, preserved guest/residents and pause-save replay at all fixed aspects/cameras')


if __name__=='__main__':main()
