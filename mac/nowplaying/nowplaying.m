// What's playing on this Mac (any app: Spotify, a YouTube tab, Netflix, Music) and its play/pause/next controls,
// read from the private MediaRemote framework behind the menu bar's Now Playing.
// Since macOS 15.4 only Apple-entitled programs may use MediaRemote, so nowplaying.pl loads this library into
// /usr/bin/perl (which is entitled) and calls zoro_get / zoro_send. Same technique as ungive/mediaremote-adapter
// (BSD-3), written from scratch here so every line is ours.
// Build: clang -dynamiclib -fobjc-arc -framework Foundation -framework AppKit -o libzoronp.dylib nowplaying.m
#import <AppKit/AppKit.h>
#import <CommonCrypto/CommonDigest.h>
#import <Foundation/Foundation.h>
#include <dlfcn.h>

typedef void (*GetInfoFn)(dispatch_queue_t, void (^)(CFDictionaryRef));
typedef void (*GetPIDFn)(dispatch_queue_t, void (^)(int));
typedef Boolean (*SendFn)(int command, CFDictionaryRef options);

static void *mr(const char *name) {
    static void *lib;
    if (!lib) lib = dlopen("/System/Library/PrivateFrameworks/MediaRemote.framework/MediaRemote", RTLD_LAZY);
    return lib ? dlsym(lib, name) : NULL;
}

static void out(id obj) {  // one JSON line on stdout
    NSData *json = [NSJSONSerialization dataWithJSONObject:obj options:0 error:nil];
    fwrite(json.bytes, 1, json.length, stdout);
    fputc('\n', stdout);
    fflush(stdout);
}

static NSString *artId(NSData *art) {  // a short fingerprint, so the helper uploads each picture once
    if (![art isKindOfClass:NSData.class] || !art.length) return @"";
    unsigned char d[CC_SHA1_DIGEST_LENGTH];
    CC_SHA1(art.bytes, (CC_LONG)art.length, d);
    NSMutableString *hex = [NSMutableString string];
    for (int i = 0; i < 8; i++) [hex appendFormat:@"%02x", d[i]];
    return hex;
}

// Prints {"title","artist","album","app","playing","duration","elapsed","art_id"} or {} when nothing is playing.
// With ZORO_NP_ART set it prints {"art" (base64), "mime", "art_id"} instead: the picture behind art_id.
void zoro_get(void) {
    GetInfoFn getInfo = (GetInfoFn)mr("MRMediaRemoteGetNowPlayingInfo");
    GetPIDFn getPID = (GetPIDFn)mr("MRMediaRemoteGetNowPlayingApplicationPID");
    if (!getInfo || !getPID) { out(@{@"error" : @"MediaRemote unavailable"}); return; }
    dispatch_queue_t q = dispatch_queue_create("zoro.nowplaying", NULL);
    dispatch_semaphore_t done = dispatch_semaphore_create(0);
    __block NSDictionary *info = nil;
    __block int pid = 0;
    getInfo(q, ^(CFDictionaryRef d) { info = [(__bridge NSDictionary *)d copy]; dispatch_semaphore_signal(done); });
    getPID(q, ^(int p) { pid = p; dispatch_semaphore_signal(done); });
    for (int i = 0; i < 2; i++)
        if (dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, 2 * NSEC_PER_SEC))) {
            out(@{@"error" : @"MediaRemote didn't answer"});
            return;
        }
    NSString *title = info[@"kMRMediaRemoteNowPlayingInfoTitle"];
    if (!title.length) { out(@{}); return; }
    double rate = [info[@"kMRMediaRemoteNowPlayingInfoPlaybackRate"] doubleValue];
    double elapsed = [info[@"kMRMediaRemoteNowPlayingInfoElapsedTime"] doubleValue];
    NSDate *stamp = info[@"kMRMediaRemoteNowPlayingInfoTimestamp"];  // elapsed was measured at this moment
    if (rate > 0 && [stamp isKindOfClass:NSDate.class]) elapsed += -stamp.timeIntervalSinceNow * rate;
    NSString *app = [NSRunningApplication runningApplicationWithProcessIdentifier:pid].bundleIdentifier;
    NSData *art = info[@"kMRMediaRemoteNowPlayingInfoArtworkData"];
    if (getenv("ZORO_NP_ART")) {  // the artwork itself (a YouTube thumbnail, an album cover), only when asked: it's big
        out(@{@"art" : [art isKindOfClass:NSData.class] ? [art base64EncodedStringWithOptions:0] : @"",
              @"mime" : info[@"kMRMediaRemoteNowPlayingInfoArtworkMIMEType"] ?: @"", @"art_id" : artId(art)});
        return;
    }
    out(@{
        @"title" : title,
        @"artist" : info[@"kMRMediaRemoteNowPlayingInfoArtist"] ?: @"",
        @"album" : info[@"kMRMediaRemoteNowPlayingInfoAlbum"] ?: @"",
        @"app" : app ?: @"",
        @"playing" : rate > 0 ? @YES : @NO,
        @"duration" : info[@"kMRMediaRemoteNowPlayingInfoDuration"] ?: @0,
        @"elapsed" : @((long)elapsed),  // whole seconds
        @"art_id" : artId(art),
    });
}

// Prints the current state now and again (one JSON line) whenever macOS says what's playing changed; runs forever.
// Event-driven, so nothing is checked while nothing changes. A burst of notifications (a new track sends several)
// prints once, 0.3 s after the last.
void zoro_stream(void) {
    void (*reg)(dispatch_queue_t) = (void (*)(dispatch_queue_t))mr("MRMediaRemoteRegisterForNowPlayingNotifications");
    if (!reg) { out(@{@"error" : @"MediaRemote unavailable"}); return; }
    reg(dispatch_get_main_queue());
    __block dispatch_block_t pending = nil;
    void (^changed)(NSNotification *) = ^(NSNotification *n) {
        if (pending) dispatch_block_cancel(pending);
        pending = dispatch_block_create(0, ^{ zoro_get(); });
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 300 * NSEC_PER_MSEC), dispatch_get_main_queue(), pending);
    };
    for (NSString *name in @[ @"kMRMediaRemoteNowPlayingInfoDidChangeNotification",
                              @"kMRMediaRemoteNowPlayingApplicationIsPlayingDidChangeNotification",
                              @"kMRMediaRemoteNowPlayingApplicationDidChangeNotification" ])
        [NSNotificationCenter.defaultCenter addObserverForName:name object:nil queue:nil usingBlock:changed];
    zoro_get();
    CFRunLoopRun();  // until the helper goes away (stdout closes and the next write ends this process)
}

// Sends ZORO_NP_COMMAND (play, pause, toggle, next, previous) to whatever is playing; prints {"ok":bool}.
void zoro_send(void) {
    NSDictionary *ids = @{@"play" : @0, @"pause" : @1, @"toggle" : @2, @"next" : @4, @"previous" : @5};
    const char *raw = getenv("ZORO_NP_COMMAND");
    NSNumber *cmd = raw ? ids[@(raw)] : nil;
    SendFn send = (SendFn)mr("MRMediaRemoteSendCommand");
    if (!cmd || !send) { out(@{@"ok" : @NO, @"error" : cmd ? @"MediaRemote unavailable" : @"unknown command"}); return; }
    BOOL ok = send(cmd.intValue, NULL);
    // The command goes out asynchronously; if we exit now it's lost. A round-trip query on the same connection
    // returns only after the command was sent (messages stay in order), so wait for its answer.
    GetPIDFn getPID = (GetPIDFn)mr("MRMediaRemoteGetNowPlayingApplicationPID");
    dispatch_semaphore_t done = dispatch_semaphore_create(0);
    if (getPID) getPID(dispatch_queue_create("zoro.nowplaying", NULL), ^(int p) { dispatch_semaphore_signal(done); });
    dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, 2 * NSEC_PER_SEC));
    out(@{@"ok" : ok ? @YES : @NO});
}
