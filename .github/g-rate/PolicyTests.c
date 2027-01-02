#include "AutoRate.h"
#include <assert.h>

static void cadence(void){
    Session session={0};
    Gestures g={0};
    unsigned lows=0, highs=0;
    // A deterministic 60s trace. Ordinary pointer, keyboard and video activity
    // never increments a scroll or drag counter. Scroll for 1s every 12s.
    for(unsigned tick=0;tick<300;tick++){
        if(tick%60>=10 && tick%60<15)g.wheel+=3;
        unsigned value=preferred(&session,BatterySource,(double)tick/5,g,true,false);
        if(value==60)lows++;
        else if(value==90)highs++;
        else assert(0);
    }
    assert(lows+highs==300 && lows>=200 && highs>=90);
    printf("Synthetic 60s, 5 one-second scrolls: 60 Hz %.1fs, 90 Hz %.1fs\n",lows/5.,highs/5.);
}
int main(void){
    Session s={0};
    Gestures g={.wheel=140,.leftDrag=200};
    assert(preferred(&s,BatterySource,100,g,true,false)==60);
    for(int i=1;i<=100;i++)
        assert(preferred(&s,BatterySource,100+i*.2,g,true,false)==60);
    g.wheel++; assert(preferred(&s,BatterySource,120.2,g,true,false)==60);
    g.wheel++; assert(preferred(&s,BatterySource,120.8,g,true,false)==60);
    g.wheel++; assert(preferred(&s,BatterySource,121,g,true,false)==90);
    assert(preferred(&s,BatterySource,122,g,true,false)==90);
    assert(preferred(&s,BatterySource,123,g,true,false)==90);
    assert(preferred(&s,BatterySource,123.999,g,true,false)==90);
    assert(preferred(&s,BatterySource,124,g,true,false)==60);
    g.leftDrag+=8;assert(preferred(&s,BatterySource,124.2,g,true,false)==90);
    g.rightDrag+=3;assert(preferred(&s,BatterySource,125,g,true,false)==90);
    g.otherDrag+=3;assert(preferred(&s,BatterySource,126,g,true,false)==90);
    assert(preferred(&s,ACSource,126.1,g,true,false)==120);
    assert(preferred(&s,ACSource,136,g,true,true)==120);
    assert(preferred(&s,BatterySource,137,g,true,false)==60);
    assert(preferred(&s,BatterySource,137.2,g,true,true)==90);
    assert(preferred(&s,BatterySource,138,g,true,false)==90);
    assert(preferred(&s,BatterySource,139,g,true,false)==90);
    assert(preferred(&s,BatterySource,140.2,g,true,false)==60);
    g.wheel+=50;assert(preferred(&s,BatterySource,140.4,g,true,false)==90);
    assert(preferred(&s,BatterySource,140.6,g,false,false)==0);
    g.wheel+=500;assert(preferred(&s,BatterySource,140.8,g,true,false)==60);
    g=(Gestures){0};assert(preferred(&s,BatterySource,141,g,true,false)==60);
    g.wheel=UINT32_MAX;assert(preferred(&s,BatterySource,141.2,g,true,false)==60);
    g.wheel=0;assert(preferred(&s,BatterySource,141.4,g,true,false)==60);
    g.wheel=50;assert(preferred(&s,BatterySource,152,g,true,false)==60);
    g.wheel=70;assert(preferred(&s,BatterySource,151,g,true,false)==60);
    assert(preferred(&s,UnknownSource,164,g,true,true)==0);
    assert(preferred(&s,ACSource,180,g,false,true)==0);
    assert(preferred(&s,BatterySource,NAN,g,true,true)==0);
    cadence();
    Metrics m=parseMetrics("[swap stats] validated=318 flips=4 latches=224 retires=405\n[dpu9 refresh] attempts=2 ok=2 fail=0 err=0 req=90 intf_vp=114 dsi_total=0x11a0 cur=90 frc=1/0/0\n");
    assert(m.valid&&m.hz==90&&m.counts&&m.frames==224&&m.good==2);
    Metrics bad=parseMetrics("[swap stats] validated=3\nother latches=2\n");
    assert(!bad.valid&&!bad.counts);
    Metrics next=m;next.hz=60;next.good++;
    assert(appliedOK(m,next,60)&&!appliedOK(m,next,90));
    next.failed++;assert(!appliedOK(m,next,60));
    next=m;next.frcFailed++;assert(!appliedOK(m,next,90));
    next=m;next.error=1;assert(!appliedOK(m,next,90));
    assert(!appliedOK(m,bad,60));
    puts("PASS reading, isolated wheel, scroll, drags, remote, AC, wake, counter reset and panel errors");
}
