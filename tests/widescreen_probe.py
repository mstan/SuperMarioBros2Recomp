"""Isolated TCP fixtures for SMB2 USA. All outputs and saves stay under --out.

The untouched executable's scripted frame hashes are the stock regression
baseline. Live native background coverage is the renderer's terrain oracle.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
import ctypes
from ctypes import wintypes

class Probe:
    def __init__(self, exe, rom, out, aspect='32:9', port=5490, extra=(), mods=None, state=None):
        self.out=Path(out).resolve(); self.out.mkdir(parents=True,exist_ok=False)
        exe=Path(exe).resolve()
        for name in (exe.name,'SDL2.dll'): shutil.copy2(exe.parent/name,self.out/name)
        if mods:shutil.copytree(mods,self.out/'mods')
        if state:(self.out/'mods/state.toml').write_text(state)
        env=dict(os.environ,NESRECOMP_NO_LAUNCHER='1',NESRECOMP_START_PAUSED='1',
                 NESRECOMP_DEBUG_PORT=str(port),NESRECOMP_INTERP_FALLBACK='off',
                 NESRECOMP_DISPATCH_MISS='fatal')
        self.log=(self.out/'runner.log').open('w')
        args=[str(self.out/exe.name),str(Path(rom).resolve()),*extra]
        if aspect is not None:args+=['--widescreen',aspect]
        if aspect!='fit':args+=['--smoke','1000000','--smoke-output',str(self.out/'smoke.json')]
        si=subprocess.STARTUPINFO();si.dwFlags|=subprocess.STARTF_USESHOWWINDOW;si.wShowWindow=0
        self.proc=subprocess.Popen(args,cwd=self.out,env=env,stdout=self.log,stderr=subprocess.STDOUT,startupinfo=si)
        self.seq=0
        try:
            deadline=time.monotonic()+30
            while True:
                if self.proc.poll() is not None: raise RuntimeError('Runner exited: '+str(self.out/'runner.log'))
                try: self.sock=socket.create_connection(('127.0.0.1',port),timeout=5);break
                except OSError:
                    if time.monotonic()>deadline: raise
                    time.sleep(.1)
            self.sock.settimeout(30);self.stream=self.sock.makefile('rwb',buffering=0)
            assert self.cmd('frame')['frame']==0
            self.cmd('set_turbo',enabled=1)
        except BaseException:self.close();raise
    def cmd(self,cmd,**kw):
        self.seq+=1
        self.stream.write((json.dumps(dict(id=self.seq,cmd=cmd,**kw))+'\n').encode())
        while True:
            line=self.stream.readline()
            if not line:raise RuntimeError('Runner connection closed')
            r=json.loads(line)
            if r.get('id')==self.seq:
                if r.get('ok') is False:raise RuntimeError(r)
                return r
    def advance(self,frames,buttons=0,resize=None):
        target=self.cmd('frame')['frame']+frames
        self.cmd('set_input',buttons=f'{buttons:02x}')
        self.cmd('run_to_frame',frame=target)
        if resize:self.resize(*resize)
        while True:
            line=self.stream.readline()
            if not line:raise RuntimeError('Runner exited while advancing')
            if json.loads(line).get('event')=='run_to_done':break
    def resize(self,width,height):
        u=ctypes.WinDLL('user32',use_last_error=True)
        cb=ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
        u.EnumWindows.argtypes=[cb,wintypes.LPARAM]
        u.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
        u.GetClassNameW.argtypes=[wintypes.HWND,wintypes.LPWSTR,ctypes.c_int]
        u.GetClientRect.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.RECT)]
        u.GetWindowRect.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.RECT)]
        u.SetWindowPos.argtypes=[wintypes.HWND,wintypes.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,wintypes.UINT]
        windows=[]
        @cb
        def visit(hwnd,_):
            pid=wintypes.DWORD();u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
            name=ctypes.create_unicode_buffer(128);u.GetClassNameW(hwnd,name,len(name))
            if pid.value==self.proc.pid and name.value=='SDL_app':windows.append(hwnd)
            return True
        u.EnumWindows(visit,0);assert len(windows)==1,windows
        hwnd=windows[0];client=wintypes.RECT();outer=wintypes.RECT()
        u.GetClientRect(hwnd,ctypes.byref(client));u.GetWindowRect(hwnd,ctypes.byref(outer))
        assert u.SetWindowPos(hwnd,None,-20000,-20000,width+outer.right-outer.left-client.right,
                              height+outer.bottom-outer.top-client.bottom,0x14)
    def ram(self):
        return b''.join(bytes.fromhex(self.cmd('read_ram',addr=f'{a:04x}',len=256)['hex']) for a in range(0,0x800,256))
    def capture(self,name):
        ram=self.ram();(self.out/f'{name}.ram').write_bytes(ram)
        self.cmd('screenshot',path=(self.out/f'{name}.png').as_posix())
        rec=self.cmd('smb2_ws_state');rec['frame']=self.cmd('frame')['frame']
        rec['player']=[ram[0x14]*256+ram[0x28],ram[0x1e]*256+ram[0x32]]
        rec['enemies']=[dict(slot=i,state=ram[0x51+i],type=ram[0x90+i],
                             x=ram[0x15+i]*256+ram[0x29+i],y=ram[0x1f+i]*256+ram[0x33+i]) for i in range(9) if ram[0x51+i]]
        (self.out/f'{name}.json').write_text(json.dumps(rec,indent=2))
        print(name,json.dumps(rec),flush=True)
        if rec['terrain_samples']:assert rec['terrain_errors']==0,(name,rec)
        return rec
    def close(self):
        if hasattr(self,'proc') and self.proc.poll() is None:
            self.proc.terminate()
            try:self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()
        if hasattr(self,'stream'):self.stream.close()
        if hasattr(self,'sock'):self.sock.close()
        self.log.close()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ('exe','rom','out'):ap.add_argument('--'+key,required=True)
    ap.add_argument('--aspect',default='32:9');ap.add_argument('--port',type=int,default=5490)
    ap.add_argument('--native',action='store_true')
    args=ap.parse_args()
    p=Probe(args.exe,args.rom,args.out,args.aspect,args.port,extra=['--widescreen-enemies','native'] if args.native else [])
    try:
        p.advance(480,resize=(1920,540) if args.aspect=='fit' else None)
        p.advance(2,0x10);p.advance(180);p.advance(2,0x80);p.advance(900)
        p.capture('falling')
        p.advance(424,1);p.capture('entry_bottom')
        p.advance(100,1);p.capture('entry_door')
        p.advance(20,8);p.advance(150);p.capture('area_start')
        p.cmd('save_state',path=(p.out/'area_start.sav').as_posix())
        for i in range(4):
            p.advance(80,0x81 if i%2==0 else 1);p.capture(f'walk{i}')
        state=(p.out/'replay.sav').as_posix();p.cmd('save_state',path=state)
        p.advance(30,1);fresh=p.ram();p.cmd('screenshot',path=(p.out/'fresh.png').as_posix())
        p.cmd('load_state',path=state);p.advance(30,1);restored=p.ram()
        (p.out/'fresh.ram').write_bytes(fresh);(p.out/'restored.ram').write_bytes(restored)
        p.cmd('screenshot',path=(p.out/'restored.png').as_posix())
        assert fresh==restored,'save/load guest state changed'
        assert (p.out/'fresh.png').read_bytes()==(p.out/'restored.png').read_bytes(),'save/load picture changed'
        if args.aspect=='fit':
            for width,height,expected in [(1600,900,426),(2100,900,560),(1920,540,854),(640,600,256)]:
                p.advance(40,resize=(width,height));rec=p.cmd('smb2_ws_state')
                assert rec['width']==expected,rec
                print('PASS Fit resize',width,height,expected,flush=True)
        p.cmd('quit');assert p.proc.wait(timeout=10)==0
        log=(p.out/'runner.log').read_text(errors='replace')
        assert 'DISPATCH MISS' not in log
    finally:p.close()

if __name__=='__main__':main()
