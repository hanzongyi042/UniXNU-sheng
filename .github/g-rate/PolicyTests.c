#include "AutoRate.h"
#include <assert.h>
int main(void) {
    Session s={0};
    assert(preferred(&s,BatterySource,100,0,true,false,false)==90);
    assert(preferred(&s,BatterySource,109.99,9.99,true,false,false)==90);
    assert(preferred(&s,BatterySource,110,10,true,false,false)==60);
    assert(preferred(&s,BatterySource,112,0,true,false,false)==90);
    assert(preferred(&s,BatterySource,130,17,true,true,false)==90);
    assert(preferred(&s,BatterySource,139.99,27,true,false,false)==90);
    assert(preferred(&s,BatterySource,140,28,true,false,false)==60);
    assert(preferred(&s,BatterySource,141,29,true,false,true)==90);
    assert(preferred(&s,ACSource,150,0,true,false,false)==120);
    assert(preferred(&s,ACSource,152,400,true,true,true)==120);
    assert(preferred(&s,BatterySource,153,42,true,false,false)==60);
    assert(preferred(&s,UnknownSource,164,42,true,true,true)==0);
    assert(preferred(&s,ACSource,180,333,false,true,true)==0);
    assert(preferred(&s,BatterySource,184,344,false,false,false)==0);
    assert(preferred(&s,BatterySource,185,NAN,true,false,false)==90);
    Metrics m=parseMetrics("[swap stats] validated=318 flips=4 latches=224 retires=405\n[dpu9 refresh] attempts=2 ok=2 fail=0 err=0 req=90 intf_vp=114 dsi_total=0x11a0 cur=90 frc=1/0/0\n");
    assert(m.valid&&m.hz==90&&m.counts&&m.frames==224&&m.good==2);
    assert(!movement(&s,m,201));
    m.frames+=1;assert(!movement(&s,m,202));
    m.frames+=24;assert(movement(&s,m,203));
    m.frames=0;assert(!movement(&s,m,204));
    m.frames=600;assert(!movement(&s,m,400));
    Metrics bad=parseMetrics("[swap stats] validated=3\nother latches=2\n");
    assert(!bad.valid&&!bad.counts);
    Metrics next=m;next.hz=60;next.good++;
    assert(appliedOK(m,next,60)&&!appliedOK(m,next,90));
    next.failed++;assert(!appliedOK(m,next,60));
    next=m;next.frcFailed++;assert(!appliedOK(m,next,90));
    assert(!appliedOK(m,bad,60));
    puts("PASS idle boundary, interaction, streaming, remote, power transitions, sleep, counter reset and mode feedback");
}
