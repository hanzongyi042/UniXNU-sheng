// Discrete rate policy for the built-in panel. Clock values use monotonic seconds.
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <math.h>
#include <string.h>
#include <stdio.h>
enum PowerInput {UnknownSource, BatterySource, ACSource};
// No keystrokes, cursor coordinates, window contents or event taps.
typedef struct {
    uint32_t wheel, leftDrag, rightDrag, otherDrag;
} Gestures;
typedef struct {
    double highUntil, sampledAt, pulseAt;
    Gestures previous;
    bool validSample, hadPulse;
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
// Two events in a short burst are enough. Isolated wheel ticks stay at 60.
// An ordinary mouse move, keyboard repeat, movie or high compositor frame count
// cannot, on their own, trigger a high rate.
static inline uint32_t advanceCount(uint32_t a, uint32_t b) {
    return b>=a && b-a<=16384 ? b-a : 0;
}
static inline unsigned preferred(Session *s, enum PowerInput p, double stamp,
                                 Gestures cur, bool screenReady, bool remote) {
    if(!screenReady || p==UnknownSource || !isfinite(stamp)) {
        *s=(Session){0};
        return 0;
    }
    if(p==ACSource) { *s=(Session){0}; return 120; }
    if(s->validSample && (stamp<s->sampledAt || stamp-s->sampledAt>1.5))
        *s=(Session){0};
    if(s->validSample) {
        const Gestures old=s->previous;
        const uint32_t n=advanceCount(old.wheel,cur.wheel)
            +advanceCount(old.leftDrag,cur.leftDrag)
            +advanceCount(old.rightDrag,cur.rightDrag)
            +advanceCount(old.otherDrag,cur.otherDrag);
        if(n) {
            if(n>=2 || (s->hadPulse && stamp-s->pulseAt<=0.45) || stamp<s->highUntil)
                s->highUntil=stamp+3.0;
            s->pulseAt=stamp;
            s->hadPulse=true;
        }
    }
    s->previous=cur;
    s->validSample=true;
    s->sampledAt=stamp;
    if(remote) s->highUntil=stamp+3.0;
    return stamp<s->highUntil ? 90 : 60;
}
