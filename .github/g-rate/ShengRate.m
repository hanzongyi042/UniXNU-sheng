// Opt-in, session-only control for the UniXNU sheng panel. ARC, macOS 13+.
#import <AppKit/AppKit.h>
#import <CoreGraphics/CoreGraphics.h>
#import <IOKit/ps/IOPowerSources.h>
#import <IOKit/pwr_mgt/IOPMLib.h>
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
static bool playbackHint(void) {
    CFDictionaryRef raw=NULL;
    if (IOPMCopyAssertionsStatus(&raw)!=kIOReturnSuccess || !raw) return false;
    NSDictionary *d=CFBridgingRelease(raw);
    return [d[@"PreventUserIdleDisplaySleep"] boolValue] || [d[@"NoDisplaySleepAssertion"] boolValue];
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
    printf("G 驱动反馈=%d  面板=%u Hz  帧计数可读=%d  供电=%s\n",
            x.valid,x.hz,x.counts,sourceName(inputSource()).UTF8String);
    BOOL ready=isPanel(d) && hz(m)>0 && opts.count==3 && x.valid && (!x.hz||x.hz==hz(m));
    CFRelease(m);return ready?0:2;
}
@interface ShengRate : NSObject <NSApplicationDelegate, NSMenuDelegate>
@end
@implementation ShengRate {
    NSStatusItem *item;
    NSMenuItem *stateItem,*autoItem,*streamItem,*infoItem;
    NSTimer *timer;
    NSDictionary<NSNumber *,id> *choices;
    id original;
    CGDirectDisplayID panel;
    BOOL automatic,holdMedia,changed,screenSleep,machineSleep,inactive,locked;
    unsigned confirmed,pending;
    Metrics before;
    Session session;
    double verifyAt,notBefore,lastChange;
    NSString *state;
}
- (void)refreshTitle {
    item.button.title=automatic?[NSString stringWithFormat:@"自适应 %u",confirmed]:changed?[NSString stringWithFormat:@"%u Hz",confirmed]:@"刷率";
    item.button.toolTip=state;
}
- (void)display:(NSString *)s {state=s; [self refreshTitle];}
- (BOOL)awake {return !screenSleep&&!machineSleep&&!inactive&&!locked;}
- (void)endTimer { [timer invalidate];timer=nil; }
- (void)startTimer {
    [self endTimer];
    if(![self awake] || (!automatic && !pending))return;
    timer=[NSTimer scheduledTimerWithTimeInterval:0.5 target:self selector:@selector(tick:) userInfo:nil repeats:YES];
    timer.tolerance=0.05;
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
    [self startTimer];
}
- (NSMenuItem *)add:(NSString *)title action:(SEL)action number:(NSInteger)n {
    NSMenuItem *m=[[NSMenuItem alloc] initWithTitle:title action:action keyEquivalent:@""];
    m.target=self; m.tag=n; [item.menu addItem:m];return m;
}
- (void)applicationDidFinishLaunching:(NSNotification *)n {
    item=[NSStatusBar.systemStatusBar statusItemWithLength:NSVariableStatusItemLength];
    item.menu=[[NSMenu alloc] initWithTitle:@"Sheng 刷新率"];
    item.menu.delegate=self;
    stateItem=[self add:@"等待检查" action:NULL number:0];
    infoItem=[self add:@"当前模式" action:NULL number:0];
    [item.menu addItem:NSMenuItem.separatorItem];
    for (unsigned value=60;value<=120;value+=30)
        [self add:[NSString stringWithFormat:@"手动 %u Hz",value] action:@selector(manual:) number:value];
    [item.menu addItem:NSMenuItem.separatorItem];
    autoItem=[self add:@"启用自动切换" action:@selector(enable:) number:0];
    streamItem=[self add:@"手动标记视频或远控" action:@selector(hold:) number:0];
    [self add:@"停止并恢复原刷新率" action:@selector(stop:) number:0];
    [self add:@"退出并恢复" action:@selector(quit:) number:0];
    NSNotificationCenter *nc=NSWorkspace.sharedWorkspace.notificationCenter;
    for (NSString *name in @[NSWorkspaceScreensDidSleepNotification,NSWorkspaceScreensDidWakeNotification,NSWorkspaceWillSleepNotification,NSWorkspaceDidWakeNotification,NSWorkspaceSessionDidBecomeActiveNotification,NSWorkspaceSessionDidResignActiveNotification])
        [nc addObserver:self selector:@selector(powerEvent:) name:name object:nil];
    for(NSString *name in @[@"com.apple.screenIsLocked",@"com.apple.screenIsUnlocked"])
        [NSDistributedNotificationCenter.defaultCenter addObserver:self selector:@selector(powerEvent:) name:name object:nil];
    [self display:@"手动模式 · 未修改刷新率"];
}
- (void)menuWillOpen:(NSMenu *)menu {
    stateItem.title=state?:@"已停止";
    CGDisplayModeRef mode=CGDisplayCopyDisplayMode(CGMainDisplayID());
    Metrics x=metrics();
    infoItem.title=[NSString stringWithFormat:@"%@ · 系统 %u Hz · 面板 %u Hz",sourceName(inputSource()),hz(mode),x.hz];
    if(mode)CFRelease(mode);
    autoItem.state=automatic?NSControlStateValueOn:NSControlStateValueOff;
    streamItem.state=holdMedia?NSControlStateValueOn:NSControlStateValueOff;
}
- (BOOL)prepare {
    if (pending || ![self awake])return NO;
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
    original=nil;choices=nil;pending=confirmed=0;automatic=holdMedia=changed=NO;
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
    automatic=holdMedia=NO;[self endTimer];
    [self apply:(unsigned)m.tag];
}
- (void)enable:(id)sender {
    if (automatic){[self stop:nil];return;}
    if (![self prepare])return;
    if (inputSource()==UnknownSource){[self fail:@"无法判断供电"];return;}
    automatic=YES;session=(Session){0};
    [self display:@"已启用自动切换"];[self startTimer];[self tick:nil];
}
- (void)hold:(id)sender {
    if(!automatic){[self display:@"先启用自动切换，再标记视频或远控"];return;}
    holdMedia=!holdMedia;
    [self display:holdMedia?@"已标记为视频或远控":@"自动判断视频或远控"];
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
    if(!isPanel(panel)){[self fail:@"内屏已不可用"];return;}
    if(pending) {
        if(stamp<verifyAt)return;
        Metrics x=metrics();
        id current=CFBridgingRelease(CGDisplayCopyDisplayMode(panel));
        CGDisplayModeRef m=(__bridge CGDisplayModeRef)current;
        if(!(compatible(m,(__bridge CGDisplayModeRef)original)&&hz(m)==pending&&appliedOK(before,x,pending))) {
            if(stamp-lastChange<1.6 && x.valid && x.failed==before.failed && x.frcFailed==before.frcFailed)return;
            [self fail:@"面板切档未通过复核"];return;
        }
        confirmed=pending;pending=0;session.validSample=false;
        changed=confirmed!=hz((__bridge CGDisplayModeRef)original);
        [self display:[NSString stringWithFormat:@"%@ %u Hz · 已核对",automatic?@"自动":@"手动",confirmed]];
        if(!automatic)[self endTimer];
        return;
    }
    if(!automatic)return;
    enum PowerInput src=inputSource();
    if(src==UnknownSource){[self fail:@"无法判断供电"];return;}
    double idle=CGEventSourceSecondsSinceLastEventType(kCGEventSourceStateCombinedSessionState,(CGEventType)kCGAnyInputEventType);
    Metrics x=metrics();
    if(!x.valid || (x.hz && x.hz!=confirmed)){[self fail:@"面板状态改变"];return;}
    bool motion=movement(&session,x,stamp);
    bool streaming=holdMedia || motion || playbackHint();
    unsigned target=preferred(&session,src,stamp,idle,true,streaming,remoteForeground());
    if(target && target!=confirmed)[self apply:target];
}
- (void)quit:(id)sender {[NSApp terminate:nil];}
- (void)applicationWillTerminate:(NSNotification *)n { [self restore]; }
@end
int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if(argc==2 && !strcmp(argv[1],"--probe"))return probe();
        if(argc!=1)return 2;
        NSApplication *app=NSApplication.sharedApplication;
        [app setActivationPolicy:NSApplicationActivationPolicyAccessory];
        __attribute__((objc_precise_lifetime)) ShengRate *delegate=[ShengRate new];app.delegate=delegate;
        [app run];(void)delegate;return 0;
    }
}
