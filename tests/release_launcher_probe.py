"""Capture the real shared launcher and its experimental Mods toggle from a package.

Linux: run under xvfb-run with SDL_VIDEODRIVER=x11 and software OpenGL.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import zipfile


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--package', type=Path, required=True)
    ap.add_argument('--rom', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    if args.package.suffix == '.zip':
        with zipfile.ZipFile(args.package) as archive:
            archive.extractall(out)
        command = [str(out / 'SuperMarioBros2Recomp.exe'), '--launcher']
    else:
        image = out / args.package.name
        shutil.copy2(args.package, image)
        image.chmod(0o755)
        command = [str(image), '--appimage-extract-and-run', '--launcher']
    (out / 'rom.cfg').write_text(str(args.rom.resolve()))
    env = dict(os.environ)
    for key in ('NESRECOMP_NO_LAUNCHER', 'NESRECOMP_START_PAUSED', 'NESRECOMP_DEBUG_PORT'):
        env.pop(key, None)
    env['LNG_SCRIPT'] = (f'wait:10;shot:{out.as_posix()}/dashboard.png;click:1020,47;'
                         f'wait:10;shot:{out.as_posix()}/mods.png;click:65,304;'
                         f'wait:10;shot:{out.as_posix()}/mods_enabled.png;quit')
    options = {}
    if os.name == 'nt':
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
        options['startupinfo'] = si
    with (out / 'launcher.log').open('w') as log:
        subprocess.run(command, cwd=out, env=env, stdout=log, stderr=subprocess.STDOUT,
                       check=True, timeout=45, **options)
    for name in ('dashboard', 'mods', 'mods_enabled'):
        assert (out / f'{name}.png').exists(), name
    print('PASS packaged shared launcher capture:', out)


if __name__ == '__main__':
    main()
