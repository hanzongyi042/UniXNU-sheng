// Discrete rate policy for the built-in panel. Clock values use monotonic seconds.
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <math.h>
#include <string.h>
#include <stdio.h>
enum PowerInput {UnknownSource, BatterySource, ACSource};
typedef struct {
    double highUntil;
    double lastSample;
    unsigned previousFrames;
    bool validSample;
} Session;
typedef struct {
    bool valid,counts;
    unsigned attempts,good,failed,error,requested,hz,frcFailed;
    unsigned frames;
} Metrics;
static inline Metrics parseMetrics(const char *buf) {
    Metrics m={0};
    const char *p=strstr(buf,"[dpu9 refresh] ");
    unsigned v=0,d=0,f=0,fe=0;
    if(p) m.valid=sscanf(p,"[dpu9 refresh] attempts=%u ok=%u fail=%u err=%u req=%u intf_vp=%u dsi_total=0x%x cur=%u frc=%u/%u/%u",
        &m.attempts,&m.good,&m.failed,&m.error,&m.requested,&v,&d,&m.hz,&f,&m.frcFailed,&fe)==11;
    const char *q=strstr(buf,"[swap stats] ");
    const char *s=q?strstr(q," latches="):NULL;
    if(s && s<q+strcspn(q,"\n"))m.counts=sscanf(s," latches=%u",&m.frames)==1;
    return m;
}
static inline bool appliedOK(Metrics prev,Metrics next,unsigned needed) {
    return prev.valid && next.valid && next.hz==needed && next.error==0 &&
        prev.failed==next.failed && prev.frcFailed==next.frcFailed && next.good>=prev.good;
}
static inline bool movement(Session *s, Metrics m, double stamp) {
    const double dt=stamp-s->lastSample;
    bool moving=false;
    if (m.counts && s->validSample && dt>=0.45 && dt<=3.0) {
        const unsigned delta=m.frames-s->previousFrames;
        moving=delta<=300.0*dt && delta>=6.0*dt;
    }
    s->lastSample=stamp; s->previousFrames=m.frames; s->validSample=m.counts;
    return moving;
}
static inline unsigned preferred(Session *s, enum PowerInput p, double stamp, double idle,
                                  bool screenReady, bool video, bool remote) {
    if(!screenReady || p==UnknownSource || !isfinite(stamp)) return 0;
    if(p==ACSource)return 120;
    if(video || remote) s->highUntil=stamp+10.0;
    if(!isfinite(idle) || idle<0.0 || idle<10.0 || stamp<s->highUntil)return 90;
    return 60;
}
