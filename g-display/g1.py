"""Apply only G1's verified panel restore delta after G has validated its own tree."""
import hashlib, json, pathlib, subprocess, sys
base = pathlib.Path(sys.argv[1]).resolve()
here = pathlib.Path(__file__).resolve().parent
manifest = json.loads((here / 'g1-lock.json').read_bytes())
patch = here / 'g1.patch'
def check(v, why):
    if not v:
        raise ValueError(why)
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
allowed = {
    'package/ShengPanelPower.h', 'package/ShengPanelPower.cpp', 'package/ShengDpu9Backend.cpp',
    'package/BootDiagExport.c', 'package/tests/sheng_dpu9_backend_host.cpp',
    'package/tests/panel_power_host.c', 'scripts/check-panel-power-host.py',
}
check(digest(patch) == manifest['patch'], 'wrong delta')
touched = []
for line in patch.read_text().splitlines():
    if line.startswith('--- a/'): touched.append(line[6:])
check(set(touched) == allowed and len(touched) == len(allowed), 'unexpected patches')
def verify(phase):
    hashes = manifest[phase]
    check(set(hashes) == allowed, 'unrecognized paths')
    for k,h in hashes.items():
        check((base / k).is_file() and not (base / k).is_symlink() and digest(base / k)==h, phase+' '+k)
verify('input')
for args in (['--check'],[]):
    subprocess.run(['git','-c','core.autocrlf=false','apply','--whitespace=error',*args,str(patch)], cwd=base, check=True)
verify('output')
print('G1 verified: only panel, DPU committed mode, cold restore diagnostic and host tests')
