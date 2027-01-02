"""Stage sheng refresh selection and TLBI range on the previously checked F tree."""
from pathlib import Path
import json,sys,hashlib,subprocess,importlib.util,re,os,tempfile
kit=Path(__file__).resolve().parent
board,core,gop=map(lambda s:Path(s).resolve(),sys.argv[1:4])
lock=json.loads((kit/'g-lock.json').read_bytes())
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check(v,l):
    if not v:raise ValueError(l)
def head(p):return subprocess.check_output(['git','rev-parse','HEAD'],cwd=p).strip().decode()
for p,r in [(board,'f2fb2f282437f0b2a0429e8857b07e20892c94a9'),(core,'114d5fa7cfd0a8108a5c40e95dea0fd6c6aa1197'),(gop,'9c23b508716d5aef18e2cbc319fcb7c8c1e00444')]:
    check(head(p)==r,'base pin '+p.name)
for n,sha in lock['files'].items():check(digest(kit/n)==sha,n)
for d,n in ((board,'device.patch'),(core,'build.patch')):
    for args in (['--check'],[]):subprocess.run(['git','apply','--whitespace=nowarn',*args,str(kit/n)],cwd=d,check=True)
tlb='sheng-arm64-tlbirange.patch'
folder=board/'patches/xnu-12377'
seq=(folder/'series').read_text().strip().splitlines()
check(seq[-1]==tlb and seq.count(tlb)==1,'tlbirange patch order')
check(not (folder/tlb).exists(),'tlbirange already present')
(folder/tlb).write_bytes((kit/tlb).read_bytes())
body=(folder/tlb).read_text()
check([x.split(' b/')[1] for x in body.splitlines() if x.startswith('diff --git ')]==['pexpert/pexpert/arm64/BCM2837.h','osfmk/arm64/tlb.h'],'unexpected memory changes')
check('__ARM_RANGE_TLBI__' in body and body.count('.arch_extension tlb-rmi')>=10,'TLBI range declarations')
pkg=board/'package'
panel=pkg/'display/G-panel.patch'
panel.write_bytes((kit/'panel.patch').read_bytes())
path=board/'scripts/sheng_dpu9_frontend.py'
anchor='        for name in INCLUDES:'
source=path.read_bytes()
check(source.count(anchor.encode())==1 and b"guard = board / 'F-standby.patch'" in source,'F guard')
inject="""        select_patch = board / 'G-panel.patch'
        if hashlib.sha256(select_patch.read_bytes()).hexdigest() != 'SHA_PANEL':
            raise ValueError('Panel delta mismatch')
        subprocess.run(['patch', '-f', '-s', '-F', '0', '-p1', '-i', str(select_patch)], cwd=work, check=True, timeout=30)
        if hashlib.sha256((work / 'NativeLegacyDisplay.cpp').read_bytes()).hexdigest() != 'SHA_OUTPUT':
            raise ValueError('Panel output mismatch')
""".replace('SHA_PANEL',lock['files']['panel.patch']).replace('SHA_OUTPUT',lock['front_final'])
path.write_bytes(source.replace(anchor.encode(),(inject+anchor).encode()))
spec=importlib.util.spec_from_file_location('frontend',path)
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
with tempfile.TemporaryDirectory() as td:
    stage=Path(td)/'staged'
    m.stage_frontend(gop,pkg/'display',stage)
    txt=(stage/'NativeLegacyDisplay.cpp').read_text()
    check(all(p in txt for p in ('selectedRefreshHz','native_legacy_display_mode_switch_time','ops->setRefreshRate','acceptHardwareAwakeNow')), 'GOP modes and wake')
    check(digest(stage/'NativeLegacyDisplay.cpp')==lock['front_final'],'final GOP digest')
    print('Verified four-layer frontend with clock guards and manual timing selection',lock['front_final'])
dpu=(pkg/'ShengDpu9Backend.cpp').read_text()
check(all(re.search(r'\{\s*'+str(h)+r'u,\s*\d+u,\s*\d+u\}',dpu) for h in (30,48,50,60,90,120,144)),'modes')
check('kMaxNits = 500' in (pkg/'AppleARMBacklight.cpp').read_text(),'keep original brightness calibration')
check('objc_cpp_objs' in (core/'scripts/build-native-metal-plugin.py').read_text(),'NativeMetal 119 build support')
check('stage_addon_tools(' in (core/'scripts/build-boot-runtime.py').read_text(),'LCD override staging')
check('disp-standby=3' in (pkg/'BootWatchdogPolicy.c').read_text(),'screen standby')
check('0x4100c344u' in (pkg/'ShengSleep.cpp').read_text(),'APSS state')
if 'outputs' in lock:
    for tag,base in [('board',board),('core',core)]:
        for fn,h in lock['outputs'][tag].items():check(digest(base/fn)==h,tag+' '+fn)
print('Validated G devices: 120 Hz preferred, F brightness, 7 modes, sheng-range TLBI, NativeMetal build support')
