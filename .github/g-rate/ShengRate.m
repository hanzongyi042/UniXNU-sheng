// Opt-in, session-only control for the UniXNU sheng panel. ARC, macOS 13+.
#import <AppKit/AppKit.h>
#import <CoreGraphics/CoreGraphics.h>
#import <IOKit/ps/IOPowerSources.h>
#include <sys/sysctl.h>
#include "AutoRate.h"

static Metrics metrics(void) {
    char buf[32769]; size_t size=sizeof buf-1;
    if (sysctlbyname("kern.unixnu_disp_diag",buf,&size,NULL,0)||!size||size>=sizeof buf) return (Metrics){0};
    buf[size]=0;
    return parseMetrics(buf);
}
static enum PowerInput inputSource(void) {
    CFTypeRef snapshot=IOPSCopyPowerSourcesInfo();
    if (!snapshot) return UnknownSource;
    CFStringRef type=IOPSGetProvidingPowerSourceType(snapshot);
    CFArrayRef sources=IOPSCopyPowerSourcesList(snapshot);
    enum PowerInput result=UnknownSource;
    if (type && sources && CFArrayGetCount(sources)>0) {
        if (CFEqual(type,CFSTR("AC Power"))) result=ACSource;
        else if (CFEqual(type,CFSTR("Battery Power"))) result=BatterySource;
    }
    if (sources) CFRelease(sources);
    CFRelease(snapshot);
    return result;
}
static NSString *sourceName(enum PowerInput p) {
    return p==ACSource?@"外接电源":p==BatterySource?@"电池":@"供电未知";
}
static Gestures gestures(void) {
    const CGEventSourceStateID sid=kCGEventSourceStateCombinedSessionState;
    return (Gestures){
        CGEventSourceCounterForEventType(sid,kCGEventScrollWheel),
        CGEventSourceCounterForEventType(sid,kCGEventLeftMouseDragged),
        CGEventSourceCounterForEventType(sid,kCGEventRightMouseDragged),
        CGEventSourceCounterForEventType(sid,kCGEventOtherMouseDragged)
    };
}
static bool remoteForeground(void) {
    NSRunningApplication *app=NSWorkspace.sharedWorkspace.frontmostApplication;
    NSString *label=[NSString stringWithFormat:@"%@ %@",app.localizedName?:@"",app.bundleIdentifier?:@""];
    for (NSString *token in @[@"GT远程",@"GT 远程",@"GT Remote",@"GTRemote",@"GreenTide",@"GameViewer",@"Microsoft Remote Desktop",@"com.microsoft.rdc",@"sunlogin",@"向日葵远程",@"ToDesk",@"RustDesk",@"Moonlight"])
        if ([label localizedCaseInsensitiveContainsString:token]) return true;
    return false;
}
static double now(void) {return NSProcessInfo.processInfo.systemUptime;}
static unsigned hz(CGDisplayModeRef x) {
    if(!x) return 0;
    double value=CGDisplayModeGetRefreshRate(x);
    for (unsigned n=60;n<=120;n+=30) if(fabs(value-n)<0.6) return n;
    return 0;
}
static BOOL compatible(CGDisplayModeRef a, CGDisplayModeRef b) {
    if (!a || !b || CGDisplayModeGetWidth(a)!=CGDisplayModeGetWidth(b) ||
        CGDisplayModeGetHeight(a)!=CGDisplayModeGetHeight(b) ||
        CGDisplayModeGetPixelWidth(a)!=CGDisplayModeGetPixelWidth(b) ||
        CGDisplayModeGetPixelHeight(a)!=CGDisplayModeGetPixelHeight(b)) return NO;
    CFStringRef e=CGDisplayModeCopyPixelEncoding(a), f=CGDisplayModeCopyPixelEncoding(b);
    BOOL ok=(e&&f)?CFEqual(e,f):(!e&&!f);
    if(e) CFRelease(e);
    if(f) CFRelease(f);
    return ok;
}
static BOOL isPanel(CGDirectDisplayID d) {
    uint32_t count=0;
    return d && CGGetOnlineDisplayList(0,NULL,&count)==kCGErrorSuccess && count==1 &&
           d==CGMainDisplayID() && CGDisplayIsBuiltin(d) && CGDisplayIsActive(d) &&
           !CGDisplayIsInMirrorSet(d) && !CGDisplayIsAsleep(d);
}
static NSDictionary<NSNumber *,id> *candidates(CGDirectDisplayID d, CGDisplayModeRef original) {
    NSDictionary *opts=@{(__bridge NSString *)kCGDisplayShowDuplicateLowResolutionModes:@YES};
    NSArray *modes=CFBridgingRelease(CGDisplayCopyAllDisplayModes(d,(__bridge CFDictionaryRef)opts));
    NSMutableDictionary *result=[NSMutableDictionary dictionary];
    for (id obj in modes) {
        CGDisplayModeRef mode=(__bridge CGDisplayModeRef)obj;
        unsigned n=hz(mode);
        if (n && compatible(mode,original) && (!result[@(n)] || CGDisplayModeIsUsableForDesktopGUI(mode))) result[@(n)]=obj;
    }
    if (hz(original)) result[@(hz(original))]=(__bridge id)original;
    return result;
}
static BOOL setSessionMode(CGDirectDisplayID d, CGDisplayModeRef mode) {
    CGDisplayConfigRef cfg=NULL;
    if(!isPanel(d) || !mode || CGBeginDisplayConfiguration(&cfg)!=kCGErrorSuccess) return NO;
    if(CGConfigureDisplayWithDisplayMode(cfg,d,mode,NULL)!=kCGErrorSuccess) {
        CGCancelDisplayConfiguration(cfg); return NO;
    }
    return CGCompleteDisplayConfiguration(cfg,kCGConfigureForSession)==kCGErrorSuccess;
}
static int probe(void) {
    CGDirectDisplayID d=CGMainDisplayID();
    CGDisplayModeRef m=CGDisplayCopyDisplayMode(d);
    if(!m) {puts("无法读取当前显示模式");return 2;}
    NSDictionary *opts=candidates(d,m);
    Metrics x=metrics();
    printf("单屏内屏可操作=%d  当前=%u Hz  同分辨率可选 60=%d 90=%d 120=%d\n",
            isPanel(d),hz(m),opts[@60]!=nil,opts[@90]!=nil,opts[@120]!=nil);
    printf("G/G1 驱动反馈=%d  面板=%u Hz  帧计数可读=%d  供电=%s\n",
            x.valid,x.hz,x.counts,sourceName(inputSource()).UTF8String);
    BOOL ready=isPanel(d) && hz(m)>0 && opts.count==3 && x.valid && (!x.hz||x.hz==hz(m));
    CFRelease(m);return ready?0:2;
}
@interface ShengRate : NSObject <NSApplicationDelegate, NSMenuDelegate>
@end
@implementation ShengRate {
    NSStatusItem *item;
    NSMenuItem *stateItem,*autoItem,*infoItem;
    NSArray<NSMenuItem *> *extras;
    NSMenu *rateMenu;
    enum PowerInput cachedSource;
    BOOL remote;
    double nextPower,nextHealth,nextRemote;
    NSTimer *timer;
    NSDictionary<NSNumber *,id> *choices;
    id original;
    CGDirectDisplayID panel;
    BOOL automatic,changed,screenSleep,machineSleep,inactive,locked;
    unsigned confirmed,pending;
    Metrics before;
    Session session;
    double verifyAt,notBefore,lastChange;
    NSString *state;
}
static NSString *titleForRate(BOOL active, unsigned rate) {
    NSString *value=rate?[NSString stringWithFormat:@"%u",rate]:@"—";
    return active?[@"自适应 " stringByAppendingString:value]:value;
}
static unsigned systemRate(void) {
    CGDisplayModeRef mode=CGDisplayCopyDisplayMode(CGMainDisplayID());
    unsigned value=hz(mode);
    if(mode) CFRelease(mode);
    return value;
}
- (void)refreshTitle {
    unsigned rate=confirmed?:systemRate();
    item.button.title=titleForRate(automatic,rate);
    item.button.toolTip=[(state?:@"ShengRate") stringByAppendingString:@" · 按住 Option 点按可查看详情或退出"];
}
- (void)display:(NSString *)s {state=s; [self refreshTitle];}
- (BOOL)awake {return !screenSleep&&!machineSleep&&!inactive&&!locked;}
- (void)endTimer { [timer invalidate];timer=nil; }
- (void)startTimer {
    [self endTimer];
    if(![self awake] || (!automatic && !pending))return;
    double step=(pending || cachedSource!=ACSource)?0.20:1.0;
    timer=[NSTimer scheduledTimerWithTimeInterval:step target:self selector:@selector(tick:) userInfo:nil repeats:YES];
    timer.tolerance=step*0.15;
}
- (void)powerEvent:(NSNotification *)n {
    NSString *k=n.name;
    if ([k isEqual:NSWorkspaceScreensDidSleepNotification]) screenSleep=YES;
    if ([k isEqual:NSWorkspaceScreensDidWakeNotification]) screenSleep=NO;
    if ([k isEqual:NSWorkspaceWillSleepNotification]) machineSleep=YES;
    if ([k isEqual:NSWorkspaceDidWakeNotification]) machineSleep=NO;
    if ([k isEqual:NSWorkspaceSessionDidResignActiveNotification]) inactive=YES;
    if ([k isEqual:NSWorkspaceSessionDidBecomeActiveNotification]) inactive=NO;
    if ([k isEqual:@"com.apple.screenIsLocked"]) locked=YES;
    if ([k isEqual:@"com.apple.screenIsUnlocked"]) locked=NO;
    session=(Session){0};notBefore=now()+3.0;
    nextPower=nextHealth=nextRemote=0;cachedSource=UnknownSource;remote=NO;
    [self startTimer];
}
- (NSMenuItem *)add:(NSString *)title action:(SEL)action number:(NSInteger)n {
    NSMenuItem *m=[[NSMenuItem alloc] initWithTitle:title action:action keyEquivalent:@""];
    m.target=self; m.tag=n; [rateMenu addItem:m];return m;
}
- (void)makeMenu {
    rateMenu=[[NSMenu alloc] initWithTitle:@"ShengRate"];
    rateMenu.autoenablesItems=NO;
    for(unsigned value=60;value<=120;value+=30)
        [self add:titleForRate(NO,value) action:@selector(manual:) number:value];
    autoItem=[self add:@"自适应" action:@selector(enable:) number:0];
    NSMenuItem *line=NSMenuItem.separatorItem;
    [rateMenu addItem:line];
    stateItem=[self add:@"等待检查" action:NULL number:0];
    infoItem=[self add:@"当前模式" action:NULL number:0];
    stateItem.enabled=NO;infoItem.enabled=NO;
    NSMenuItem *stop=[self add:@"停止并恢复原刷新率" action:@selector(stop:) number:0];
    NSMenuItem *quit=[self add:@"退出并恢复" action:@selector(quit:) number:0];
    extras=@[line,stateItem,infoItem,stop,quit];
    for(NSMenuItem *m in extras)m.hidden=YES;
}
- (void)markMenu:(unsigned)value advanced:(BOOL)advanced {
    for(NSMenuItem *m in extras)m.hidden=!advanced;
    for(unsigned n=60;n<=120;n+=30){
        NSMenuItem *m=[rateMenu itemWithTag:n];
        m.state=(!automatic&&value==n)?NSControlStateValueOn:NSControlStateValueOff;
        m.enabled=(!pending && [self awake] && now()>=notBefore);
    }
    autoItem.state=automatic?NSControlStateValueOn:NSControlStateValueOff;
    autoItem.enabled=(!pending && [self awake] && now()>=notBefore);
}
- (int)checkMenu {
    [self makeMenu];
    for (int a=0;a<=1;a++) {
        automatic=(BOOL)a;
        for(unsigned hzValue=60;hzValue<=120;hzValue+=30) {
            NSString *title=[NSString stringWithFormat:a?@"自适应 %u":@"%u",hzValue];
            if(![titleForRate(automatic,hzValue) isEqual:title])return 10;
            for(int mode=0;mode<=2;mode++) {
                [self markMenu:hzValue advanced:mode==1];
                NSMutableArray *visible=[NSMutableArray array];
                unsigned checked=0;
                for(NSMenuItem *m in rateMenu.itemArray){
                    if(!m.hidden) [visible addObject:m.title];
                    if(m.state==NSControlStateValueOn){
                        ++checked;
                        if(automatic?(m!=autoItem):(m.tag!=hzValue))return 11;
                    }
                }
                if(checked!=1)return 12;
                if(mode!=1 && ![visible isEqual:@[@"60",@"90",@"120",@"自适应"]])return 13;
                if(mode==1 && visible.count!=9)return 14;
            }
        }
    }
    puts("PASS AppKit menu, checks, Option details and all six title states");
    return 0;
}
- (void)applicationDidFinishLaunching:(NSNotification *)n {
    item=[NSStatusBar.systemStatusBar statusItemWithLength:NSVariableStatusItemLength];
    [self makeMenu];
    item.menu=rateMenu;
    rateMenu.delegate=self;
    NSNotificationCenter *nc=NSWorkspace.sharedWorkspace.notificationCenter;
    for (NSString *name in @[NSWorkspaceScreensDidSleepNotification,NSWorkspaceScreensDidWakeNotification,NSWorkspaceWillSleepNotification,NSWorkspaceDidWakeNotification,NSWorkspaceSessionDidBecomeActiveNotification,NSWorkspaceSessionDidResignActiveNotification])
        [nc addObserver:self selector:@selector(powerEvent:) name:name object:nil];
    for(NSString *name in @[@"com.apple.screenIsLocked",@"com.apple.screenIsUnlocked"])
        [NSDistributedNotificationCenter.defaultCenter addObserver:self selector:@selector(powerEvent:) name:name object:nil];
    [self display:@"手动模式 · 未修改刷新率"];
}
- (void)menuNeedsUpdate:(NSMenu *)menu {
    const BOOL advanced=(NSEvent.modifierFlags & NSEventModifierFlagOption)!=0;
    unsigned value=systemRate();
    [self markMenu:value advanced:advanced];
    item.button.title=titleForRate(automatic,value);
    if(!advanced)return;
    stateItem.title=state?:@"已停止";
    Metrics x=metrics();
    NSString *feedback=x.valid && x.hz? [NSString stringWithFormat:@"%u Hz",x.hz]:@"未报告";
    infoItem.title=[NSString stringWithFormat:@"%@ · 系统 %u Hz · 面板 %@",sourceName(inputSource()),value,feedback];
}
- (BOOL)prepare {
    if (pending || ![self awake] || now()<notBefore)return NO;
    if(original)return YES;
    panel=CGMainDisplayID();
    if(!isPanel(panel)){[self display:@"只支持已唤醒的单块内屏"];return NO;}
    id first=CFBridgingRelease(CGDisplayCopyDisplayMode(panel));
    CGDisplayModeRef m=(__bridge CGDisplayModeRef)first;
    Metrics x=metrics();
    if(!x.valid || !hz(m) || (x.hz && x.hz!=hz(m))){[self display:@"缺少 G 版反馈或系统与面板不一致"];return NO;}
    choices=candidates(panel,m);
    if(choices.count!=3){[self display:@"当前分辨率未提供完整的三档"];return NO;}
    original=first;confirmed=hz(m);lastChange=-100.0;session=(Session){0};
    return YES;
}
- (BOOL)restore {
    BOOL ok=YES;
    if (original && changed) {
        CGDisplayModeRef old=(__bridge CGDisplayModeRef)original;
        id actual=CFBridgingRelease(CGDisplayCopyDisplayMode(panel));
        CGDisplayModeRef current=(__bridge CGDisplayModeRef)actual;
        ok=[self awake] && isPanel(panel) && compatible(old,current) &&
           (hz(current)==hz(old) || ((hz(current)==confirmed || (pending && hz(current)==pending)) && setSessionMode(panel,old)));
    }
    original=nil;choices=nil;pending=confirmed=0;automatic=changed=NO;
    session=(Session){0};[self endTimer];return ok;
}
- (void)fail:(NSString *)why {
    BOOL ok=[self restore];
    [self display:[why stringByAppendingString:ok?@" · 已停止":@" · 请手动核对显示设置"]];
    NSBeep();
}
- (void)stop:(id)sender {
    BOOL ok=[self restore];
    [self display:ok?@"自动已关闭 · 已释放控制":@"已停止 · 请手动核对显示设置"];
}
- (void)manual:(NSMenuItem *)m {
    if (![self prepare])return;
    automatic=NO;[self endTimer];
    [self apply:(unsigned)m.tag];
}
- (void)enable:(id)sender {
    if(automatic || ![self prepare])return;
    cachedSource=inputSource();
    if(cachedSource==UnknownSource){[self fail:@"无法判断供电"];return;}
    automatic=YES;session=(Session){0};
    nextPower=nextHealth=nextRemote=0;remote=NO;
    [self display:@"已启用自适应"];[self startTimer];[self tick:nil];
}
- (void)apply:(unsigned)target {
    if(![self awake] || pending || !original || !target)return;
    if(!isPanel(panel)){[self fail:@"显示器状态变化"];return;}
    id active=CFBridgingRelease(CGDisplayCopyDisplayMode(panel));
    CGDisplayModeRef m=(__bridge CGDisplayModeRef)active;
    before=metrics();
    if(!compatible(m,(__bridge CGDisplayModeRef)original)||hz(m)!=confirmed||
       !before.valid||(before.hz && before.hz!=confirmed)) {[self fail:@"模式已被外部更改或反馈不一致"];return;}
    if(confirmed==target){[self display:[NSString stringWithFormat:@"%@ %u Hz",automatic?@"自动":@"手动",target]];return;}
    if(automatic && now()-lastChange<0.8)return;
    pending=target;
    if(!setSessionMode(panel,(__bridge CGDisplayModeRef)choices[@(target)])){[self fail:@"切换请求失败"];return;}
    changed=YES; lastChange=now(); verifyAt=lastChange+0.4;
    [self display:@"正在核对系统与面板反馈"];[self startTimer];
}
- (void)tick:(NSTimer *)t {
    double stamp=now();
    if(![self awake] || stamp<notBefore)return;
    if(pending) {
        if(stamp<verifyAt)return;
        if(!isPanel(panel)){[self fail:@"内屏已不可用"];return;}
        Metrics x=metrics();
        id current=CFBridgingRelease(CGDisplayCopyDisplayMode(panel));
        CGDisplayModeRef m=(__bridge CGDisplayModeRef)current;
        if(!(compatible(m,(__bridge CGDisplayModeRef)original)&&hz(m)==pending&&appliedOK(before,x,pending))) {
            if(stamp-lastChange<1.6 && x.valid && x.failed==before.failed && x.frcFailed==before.frcFailed)return;
            [self fail:@"面板切档未通过复核"];return;
        }
        confirmed=pending;pending=0;nextHealth=stamp+2.0;
        changed=confirmed!=hz((__bridge CGDisplayModeRef)original);
        [self display:[NSString stringWithFormat:@"%@ %u Hz · 已核对",automatic?@"自动":@"手动",confirmed]];
        [self startTimer];
        return;
    }
    if(!automatic)return;
    if(stamp>=nextPower){
        enum PowerInput source=inputSource();
        if(source==UnknownSource){[self fail:@"无法判断供电"];return;}
        if(source!=cachedSource){
            cachedSource=source;nextRemote=0;
            [self startTimer];
        }
        nextPower=stamp+0.95;
    }
    if(stamp>=nextHealth) {
        if(!isPanel(panel)){[self fail:@"内屏已不可用"];return;}
        Metrics x=metrics();
        if(!x.valid || (x.hz && x.hz!=confirmed) || systemRate()!=confirmed){
            [self fail:@"系统或面板状态改变"];return;
        }
        nextHealth=stamp+2.0;
    }
    Gestures g={0};
    if(cachedSource==BatterySource) {
        g=gestures();
        if(stamp>=nextRemote) {remote=remoteForeground();nextRemote=stamp+0.75;}
    }
    unsigned target=preferred(&session,cachedSource,stamp,g,true,remote);
    if(target && target!=confirmed)[self apply:target];
}
- (void)quit:(id)sender {[NSApp terminate:nil];}
- (void)applicationWillTerminate:(NSNotification *)n { [self restore]; }
@end
int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if(argc==2 && !strcmp(argv[1],"--probe"))return probe();
        if(argc==2 && !strcmp(argv[1],"--check-menu")){
            [NSApplication sharedApplication];
            return [[ShengRate new] checkMenu];
        }
        if(argc!=1)return 2;
        if([NSRunningApplication runningApplicationsWithBundleIdentifier:@"local.sheng.rateswitch"].count>1){
            NSBeep();return 3;
        }
        NSApplication *app=NSApplication.sharedApplication;
        [app setActivationPolicy:NSApplicationActivationPolicyAccessory];
        __attribute__((objc_precise_lifetime)) ShengRate *delegate=[ShengRate new];app.delegate=delegate;
        [app run];(void)delegate;return 0;
    }
}
