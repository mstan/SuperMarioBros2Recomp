"""Compare stock route hashes and native-loading widescreen probe captures."""
import argparse
import json
from pathlib import Path
from PIL import Image

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ('baseline-smoke','candidate-smoke','stock-captures','wide-captures'):
        ap.add_argument('--'+key,required=True,type=Path)
    args=ap.parse_args()
    baseline=json.loads(args.baseline_smoke.read_text())
    candidate=json.loads(args.candidate_smoke.read_text())
    assert baseline['frame_hashes'], 'empty baseline'
    assert baseline['frame_hashes']==candidate['frame_hashes'], 'stock framebuffer regression'
    assert candidate['dispatch_miss_count']==0
    print('PASS stock framebuffer hashes:',len(baseline['frame_hashes']))
    for name in ('falling','entry_bottom','entry_door','area_start','walk0','walk1','walk2','walk3'):
        a=args.stock_captures/f'{name}.ram';b=args.wide_captures/f'{name}.ram'
        assert a.read_bytes()==b.read_bytes(),(name,'guest RAM differs')
        native=Image.open(args.stock_captures/f'{name}.png').convert('RGB')
        wide=Image.open(args.wide_captures/f'{name}.png').convert('RGB')
        assert native.size==(256,240) and wide.height==240
        x0=(wide.width-256)//2
        original=native.load();actual=wide.load()
        for y in range(240):
            for x in range(8,256):
                # The selected HUD mode relocates the health sprites. The
                # first eight native columns also have their own NES mask.
                if 16<=x<24 and 48<=y<112:continue
                assert original[x,y]==actual[x+x0,y],(name,x,y)
        print('PASS',name,'RAM and native pixels')

if __name__=='__main__':main()
