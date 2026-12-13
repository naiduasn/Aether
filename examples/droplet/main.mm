#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <algorithm>
#include <charconv>
#include <cstdio>
#include <cstring>

struct Pass {
    unsigned width, height, frame, seed, first, count, spp, guides;
};

static unsigned number(const char *arg, unsigned low, unsigned high) {
    unsigned n;
    auto end = arg + strlen(arg);
    auto result = std::from_chars(arg, end, n);
    if (result.ec != std::errc{} || result.ptr != end || n < low || n > high) {
        fprintf(stderr, "Expected integer in [%u,%u], got %s\n", low, high, arg);
        exit(2);
    }
    return n;
}

static void fail(NSString *reason) {
    fprintf(stderr, "%s\n", (reason ?: @"Metal setup failed").UTF8String);
    exit(1);
}

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc != 6 && argc != 7) {
            fprintf(stderr, "Usage: droplet width frame spp batch seed [guides:0|1] > frame.rgbf\n");
            return 2;
        }
        unsigned w = number(argv[1], 160, 1920);
        unsigned batch = number(argv[4], 1, 8);
        Pass p{w, 2 * ((w * 402 + 960) / 1920), number(argv[2], 0, 47),
               number(argv[5], 0, UINT32_MAX), 0, 0, number(argv[3], 1, 1024),
               argc == 7 ? number(argv[6], 0, 1) : 0};
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        if (!device) fail(@"Metal device required");
        NSError *error = nil;
        NSString *source = [NSString stringWithContentsOfFile:@"examples/droplet/drop.metal"
                                encoding:NSUTF8StringEncoding error:&error];
        if (!source) fail(error.localizedDescription);
        auto library = [device newLibraryWithSource:source options:nil error:&error];
        if (!library) fail(error.localizedDescription);
        auto kernel = [library newFunctionWithName:@"render"];
        if (!kernel) fail(@"Missing render kernel");
        auto pipeline = [device newComputePipelineStateWithFunction:kernel error:&error];
        if (!pipeline) fail(error.localizedDescription);
        auto queue = [device newCommandQueue];
        size_t bytes = w * p.height * 3 * sizeof(float) * (p.guides ? 3 : 1);
        auto rgb = [device newBufferWithLength:bytes options:MTLResourceStorageModeShared];
        if (!queue || !rgb) fail(@"Cannot allocate queue or framebuffer");
        for (p.first = 0; p.first < p.spp; p.first += batch) {
            @autoreleasepool {
                p.count = std::min(batch, p.spp - p.first);
                auto cmd = [queue commandBuffer];
                auto enc = [cmd computeCommandEncoder];
                if (!enc) fail(@"Cannot encode pass");
                [enc setComputePipelineState:pipeline];
                [enc setBuffer:rgb offset:0 atIndex:0];
                [enc setBytes:&p length:sizeof(p) atIndex:1];
                [enc dispatchThreads:MTLSizeMake(w, p.height, 1)
                      threadsPerThreadgroup:MTLSizeMake(16, 8, 1)];
                [enc endEncoding];
                [cmd commit];
                [cmd waitUntilCompleted];
                if (cmd.status != MTLCommandBufferStatusCompleted) fail(cmd.error.localizedDescription);
            }
        }
        if (fwrite(rgb.contents, 1, bytes, stdout) != bytes || fflush(stdout)) {
            perror("RGB write");
            return 1;
        }
    }
}
