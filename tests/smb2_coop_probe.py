"""Exercise native SMB2 character selection using finite scripted workloads.

No desktop automation, source ROM copies, user settings, or elapsed-time kills.
Run against a cycle build with --exe, --rom and a disposable --out directory.
"""
import argparse
import os
from pathlib import Path
import shutil
import struct
import subprocess
import zlib


def mod_record(data, record_id=b'super-mario-bros-2.coop.state', record_tag=b'MOD '):
    offset = 32  # CycState Header
    while offset + 8 <= len(data):
        tag, size = struct.unpack_from('<4sI', data, offset)
        offset += 8
        if tag == record_tag and data[offset:offset+64].split(b'\0')[0] == record_id:
            return offset + 64, data[offset+64:offset+size]
        offset += size
    raise AssertionError('Missing co-op snapshot record')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--exe', type=Path, required=True)
    ap.add_argument('--rom', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--continue-from',type=Path,help='Compare native/interpreter continuation of a current-build co-op world checkpoint')
    ap.add_argument('--continue-input',type=Path,help='Recorded absolute-frame inputs to execute after restoring the checkpoint')
    ap.add_argument('--widescreen',choices=('fit','16:9','21:9','32:9'),help='Match the checkpoint presentation setting')
    ap.add_argument('--coop-view', choices=('shared','split'), help='Match the checkpoint co-op camera')
    ap.add_argument('--expect-finisher',type=int,choices=(1,2,3,4),help='Require this bonus owner after checkpoint continuation')
    ap.add_argument('--expect-level',type=int,help='Require this running level after checkpoint continuation')
    ap.add_argument('--frames-after',type=int,default=180,help='Finite checkpoint continuation workload')
    ap.add_argument('--audio',action='store_true',help='With --continue-from: compare native/interpreter WAV output and complete local audio continuation')
    args = ap.parse_args()
    exe, rom, out = args.exe.resolve(), args.rom.resolve(), args.out.resolve()
    assert zlib.crc32(rom.read_bytes()[16:]) == 0x57ac67af
    out.mkdir(parents=True, exist_ok=False)
    baseline_mods=out/'baseline-mods'
    shutil.copytree(exe.parent/'mods'/'packages',baseline_mods/'packages')
    config=out/'config.ini'
    config.write_text('[Audio]\nEnabled=1\nVolume=0\n[Video]\nFullscreen=0\n')
    timeline = out/'selection.input'
    timeline.write_text('0 -\n180 START\n182 -\n300 A\n302 -\n'
                        '380 2:A\n382 -\n460 3:A\n462 -\n540 4:A\n542 -\n')

    def run(name, extra, success=True):
        if '--mods-root' not in extra:extra=['--mods-root',baseline_mods,*extra]
        if args.widescreen:extra=['--widescreen',args.widescreen,*extra]
        if args.coop_view:extra=['--coop-view',args.coop_view,*extra]
        with (out/f'{name}.log').open('w') as log:
            result = subprocess.run([str(exe), str(rom), '--no-save', '--config',str(config), *map(str, extra)],
                                    cwd=out, stdout=log, stderr=subprocess.STDOUT,
                                    env={**os.environ,'NESRECOMP_NO_LAUNCHER':'1','NESRECOMP_REPLAY_DIR':str(out/'diagnostics'),
                                         'SDL_AUDIODRIVER':'dummy', 'SDL_VIDEODRIVER':'dummy'},
                                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        assert (result.returncode == 0) == success, (name, result.returncode)

    if args.continue_from:
        checkpoint=args.continue_from.resolve()
        data=checkpoint.read_bytes()
        count=mod_record(data,b'super-mario-bros-2.coop.world')[1][13]
        assert count in (2,3,4),'A running multiplayer world is required'
        assert args.frames_after>0
        end=struct.unpack_from('<I',data,28)[0]+args.frames_after
        for backend in ('native','interpreter'):
            run(backend,['--coop-players',count,'--frames',end,'--load-state',checkpoint,
                         '--hash-out',out/f'{backend}.hash','--screenshot',out/f'{backend}.png',
                         '--save-state',f'{end-1}:{out/backend}.cycstate']+
                         (['--input',args.continue_input.resolve()] if args.continue_input else [])+
                         (['--wav-out',out/f'{backend}.wav'] if args.audio else [])+
                         (['--interp-only'] if backend=='interpreter' else []))
        assert (out/'native.hash').read_bytes()==(out/'interpreter.hash').read_bytes()
        assert (out/'native.png').read_bytes()==(out/'interpreter.png').read_bytes()
        assert mod_record((out/'native.cycstate').read_bytes(),b'super-mario-bros-2.coop.world')[1]== \
               mod_record((out/'interpreter.cycstate').read_bytes(),b'super-mario-bros-2.coop.world')[1]
        if args.audio:
            import wave,array
            assert (out/'native.wav').read_bytes()==(out/'interpreter.wav').read_bytes()
            with wave.open(str(out/'native.wav')) as wav:
                assert wav.getframerate()==48000 and wav.getnchannels()==1 and wav.getsampwidth()==2
                pcm=array.array('h',wav.readframes(wav.getnframes()))
                assert len(pcm)>48000 and sum(int(x)*x for x in pcm)>len(pcm)*100
            assert mod_record((out/'native.cycstate').read_bytes(),b'super-mario-bros-2.coop.audio',b'MOUT')[1]== \
                   mod_record((out/'interpreter.cycstate').read_bytes(),b'super-mario-bros-2.coop.audio',b'MOUT')[1]
            print('PASS: rendered native/interpreter WAV and complete original-driver/APU/output continuation match',flush=True)
        if args.expect_finisher:
            result=mod_record((out/'native.cycstate').read_bytes(),b'super-mario-bros-2.coop.world')[1]
            assert struct.unpack_from('<I',result)[0]>=8 and result[19]==1 and result[20]==args.expect_finisher-1
        if args.expect_level is not None:
            result=mod_record((out/'native.cycstate').read_bytes(),b'super-mario-bros-2.coop.world')[1]
            assert result[12]==1 and result[15]==args.expect_level and not result[19]
        print('PASS: current-world continuation preserves identical native/interpreter hardware hashes, complete world records and pictures',flush=True)
        return

    for count in (1, 2, 3, 4):
        flags = ['--coop-players',count, '--frames',1300, '--input',timeline]
        for backend in ('native', 'interpreter'):
            name = f'{count}p-{backend}'
            run(name, flags + (['--interp-only'] if backend == 'interpreter' else []) + [
                '--hash-out',out/f'{name}.hash', '--screenshot',out/f'{name}.png',
                '--save-state',f'430:{out/name}-selection.cycstate',
                '--save-state',f'1299:{out/name}-end.cycstate'])
        assert (out/f'{count}p-native.hash').read_bytes() == (out/f'{count}p-interpreter.hash').read_bytes()
        _, record = mod_record((out/f'{count}p-native-end.cycstate').read_bytes())
        assert record == mod_record((out/f'{count}p-interpreter-end.cycstate').read_bytes())[1]
        assert mod_record((out/f'{count}p-native-end.cycstate').read_bytes(),b'super-mario-bros-2.coop.world')[1] == \
               mod_record((out/f'{count}p-interpreter-end.cycstate').read_bytes(),b'super-mario-bros-2.coop.world')[1]
        assert len(record) == 16 and record[0] == 1
        if count == 1:
            assert record[1] == 0 and record[15] == 0
        else:
            assert record[1:5] == bytes([1,0,count,count])
            assert record[7:7+count] == bytes([0,3,2,1][:count])
            assert record[15] == 1
        print(f'{count} players: native/interpreter match, expected roster state', flush=True)

    checkpoint = out/'4p-native-selection.cycstate'
    run('restore', ['--coop-players',4, '--frames',1300,'--input',timeline,
                    '--load-state',checkpoint,'--hash-out',out/'restore.hash',
                    '--screenshot',out/'restore.png'])
    assert (out/'restore.hash').read_text().splitlines() == (out/'4p-native.hash').read_text().splitlines()[431:]
    assert (out/'restore.png').read_bytes() == (out/'4p-native.png').read_bytes()

    invalid = bytearray(checkpoint.read_bytes())
    at, record = mod_record(invalid)
    assert record[4] == 2 and record[7:9] == bytes([0,3])
    invalid[at+8] = invalid[at+7]  # Duplicate confirmed character.
    bad = out/'invalid-roster.cycstate'
    bad.write_bytes(invalid)
    run('invalid-roster', ['--coop-players',4,'--frames',1,'--load-state',bad], success=False)
    assert 'incompatible; nothing loaded' in (out/'invalid-roster.log').read_text()
    run('wrong-party-size', ['--coop-players',3,'--frames',1,'--load-state',checkpoint], success=False)
    assert 'incompatible; nothing loaded' in (out/'wrong-party-size.log').read_text()
    invalid = bytearray((out/'4p-native-end.cycstate').read_bytes())
    at, record = mod_record(invalid,b'super-mario-bros-2.coop.world')
    assert record[13] == 4
    invalid[at+13] = 3  # Valid roster, inconsistent simulation party size.
    bad = out/'invalid-world-party.cycstate'
    bad.write_bytes(invalid)
    run('invalid-world-party', ['--coop-players',4,'--frames',1,'--load-state',bad], success=False)
    assert 'incompatible; nothing loaded' in (out/'invalid-world-party.log').read_text()

    # Exercise persisted Mods activation as well as the developer CLI override.
    mods = out/'mods'
    shutil.copytree(exe.parent/'mods'/'packages', mods/'packages')
    (mods/'state.toml').write_text('format_version = 1\n[[feature]]\n'
        'package_id = "super-mario-bros-2.coop"\nid = "coop"\nenabled = true\n'
        '[feature.values]\nplayers = "3"\n')
    run('saved-mod-selection', ['--mods-root',mods,'--frames',1300,'--input',timeline,
                               '--save-state',f'1299:{out}/saved-mod-selection.cycstate'])
    _, record = mod_record((out/'saved-mod-selection.cycstate').read_bytes())
    assert record[1:5] == bytes([1,0,3,3]) and record[15] == 1

    # P1 must retain their own character and original physics after P4 confirms.
    alternate = out/'luigi-first.input'
    alternate.write_text(timeline.read_text().replace('300 A', '290 RIGHT\n292 -\n300 A'))
    run('luigi-first', ['--coop-players',4,'--frames',1300,'--input',alternate,
                        '--mem-frame',1299,'--mem-out',out/'luigi-first.mem',
                        '--screenshot',out/'luigi-first.png'])
    ram = bytes.fromhex(' '.join(line.split(':',1)[1] for line in
        (out/'luigi-first.mem').read_text().splitlines() if line.startswith('ram ')))
    assert ram[0x8f] == 3  # CurrentCharacter is P1's Luigi, not the final picker.
    image = rom.read_bytes()
    stats_offset = image[16 + 5 * 0x4000 + 0x3c9 + 3]
    source = 16 + 5 * 0x4000 + 0x3cd + stats_offset
    assert ram[0x546:0x546+23] == image[source:source+23]
    print('PASS: saved Mods selection, exact save/load continuation, invalid roster and party mismatch rejection', flush=True)
    print('PASS: P1 Luigi retains the original ROM physics after the final player confirms', flush=True)


if __name__ == '__main__':
    main()
