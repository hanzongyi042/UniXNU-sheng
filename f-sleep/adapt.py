#!/usr/bin/env python3
"""Adapt the pinned power stack to the current macOS 27.3 sensor and display sources."""
from pathlib import Path
from hashlib import sha256
import subprocess, sys, re
def check(value,label):
    if not value: raise RuntimeError(label)
def modify(path,old,new):
    data=path.read_bytes()
    check(data.count(old.encode())==1,'staging anchor: '+str(path))
    path.write_bytes(data.replace(old.encode(),new.encode()))
def sha(p):
    return sha256(p.read_bytes()).hexdigest()

device=Path(sys.argv[1]).resolve()
pkg=device/'package'
kit=Path(__file__).resolve().parent
check(subprocess.check_output(['git','rev-parse','HEAD'],cwd=device).strip()==b'f2fb2f282437f0b2a0429e8857b07e20892c94a9','board pin')
check(not (pkg/'ShengOrient.c').exists(), 'Unexpected orientation publisher')
# This board has a single ALS stream. Port the active sensor path from sheng PR377
# without enabling a second CCT stream or introducing a new orientation service.
als=pkg/'ShengAls.c'
check('qsh_pb_encode_client_disable(' in (pkg/'QcomQshAls.h').read_text(), 'ALS disable encoding')
marker='/* Keep the sensor stream alive under APSS NO_WAKEUP'
modify(als,marker,'''/* System sleep and display-only standby have different sensor policies. */
void sheng_als_sleep_quiesce(int sleeping)
{
    if (!gAls.mode || !gAls.svc_up) return;
    if (sleeping) {
        uint8_t pb[128];
        if (gAls.sensor_enabled) {
            const size_t n = qsh_pb_encode_client_disable(pb, sizeof pb, gAls.als_suid);
            if (n && send_pb(pb, n) == 0) gAls.sensor_enabled = 0;
        }
    } else if (gAls.has_suid) {
        send_enable();
    }
}

''' + marker)
# Only the ALS service is built into this board. Do not link a hook for an absent service.
sleep=pkg/'ShengSleep.cpp'
src=sleep.read_text()
check(src.count('sheng_orient_sleep_quiesce')==7,'orientation call sites')
lines=src.splitlines(keepends=True)
check(sum('sheng_orient_sleep_quiesce' in l for l in lines)==4,'orientation declaration and calls')
sleep.write_text(''.join('#if defined(SHENG_ORIENT_PUBLISHER)\n'+l+'#endif\n' if 'sheng_orient_sleep_quiesce' in l else l for l in lines))
check('armcpu_core_midr' not in src and 'armcpu_sleep_psci_control(1, 0x4100c344u)' in src,'PSCI hooks')
check('disp-standby=3' in (pkg/'BootWatchdogPolicy.c').read_text(),'display startup mode')
check('sheng_wifi_sleep_off_enabled = 4' in (pkg/'WifiNet.cpp').read_text(),'Wi-Fi default')
check('sheng_panel_bias_sleep = SHENG_PANEL_BIAS_SLEEP' in (pkg/'ShengPanelPower.cpp').read_text(),'panel policy')
# Apply the reviewed product-specific frontend delta after the stock board patch
# and its input/output digest checks. Keep the raw shared GOP pin unchanged.
manifest=__import__('json').loads((kit/'display-lock.json').read_text())
if 'board' in manifest:
    patch=kit/'board.patch'
    check(sha(patch)==manifest['board'],'board patch digest')
    subprocess.run(['git','apply','--check',str(patch)],cwd=device,check=True)
    subprocess.run(['git','apply',str(patch)],cwd=device,check=True)
    for rel,h in manifest['board_outputs'].items():
        check(sha(device/rel)==h,'board output digest')
guard=kit/'front.patch'
check(sha(guard)==manifest['patch'],'frontend patch digest')
out=pkg/'display'/'F-standby.patch'
check(not out.exists(),'clean staging area')
out.write_bytes(guard.read_bytes())
anchor="        for name in INCLUDES:"
insert="""        guard = board / 'F-standby.patch'
        if hashlib.sha256(guard.read_bytes()).hexdigest() != 'D_PATCH':
            raise ValueError('Unexpected display standby patch')
        subprocess.run(['patch', '-f', '-s', '-F', '0', '-p1', '-i', str(guard)], cwd=work, check=True, timeout=30)
        if hashlib.sha256((work / 'NativeLegacyDisplay.cpp').read_bytes()).hexdigest() != 'D_FINAL':
            raise ValueError('Unexpected guarded display frontend')
""".replace('D_PATCH',manifest['patch']).replace('D_FINAL',manifest['final'])
modify(device/'scripts'/'sheng_dpu9_frontend.py',anchor,insert+anchor)
print('Checked display and sensor integration',manifest['final'])
