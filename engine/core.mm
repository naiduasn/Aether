#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <vector>

// Private little-endian pipe from core.py. One immutable snapshot per invocation.
struct Request {
    uint32_t width, height, frame, seed, spp, batch, numerator, denominator;
    uint32_t tw, th, floats, sourceBytes;
    double shutter, camera, rampStart, rampEnd;
    uint32_t channels, bounces;
};
struct Pass {
    uint32_t width, height, frame, seed, first, count, spp, floats;
    float seconds, exposureSeconds, camera, phase, phaseStep;
    uint32_t bounces;
};
static_assert(sizeof(Request) == 88 && sizeof(Pass) == 56);

static void fail(NSString* reason) {
    fprintf(stderr, "%s\n", (reason ?: @"Metal failure").UTF8String);
    exit(1);
}

static void readBytes(void* dst, size_t size) {
    if (fread(dst, 1, size, stdin) != size)
        fail(@"Short render request");
}

int main(int argc, char** argv) {
    @autoreleasepool {
        auto device = MTLCreateSystemDefaultDevice();
        if (!device)
            fail(@"Metal required");
        auto options = [MTLCompileOptions new];
        options.mathMode = MTLMathModeSafe;
        options.languageVersion = MTLLanguageVersion3_2;
        printf("%s MSL=%lu math=%ld clang=%s flags=%s\n", device.name.UTF8String,
               (unsigned long)options.languageVersion, (long)options.mathMode,
               __clang_version__, CORE_FLAGS);
        if (argc == 2 && !strcmp(argv[1], "--identity"))
            return 0;
        bool volume = argc == 2 && !strcmp(argv[1], "--volume");
        if (argc != 1 && !volume)
            fail(@"Unknown texture mode");
        Request r;
        readBytes(&r, sizeof r);
        auto valid = [](unsigned x, unsigned limit) { return x && x <= limit; };
        if (!((r.channels == 3 && !r.bounces) || (r.channels == 9 && valid(r.bounces, 16))) ||
            !valid(r.width, 4096) || !valid(r.height, 4096) || !valid(r.spp, 65536) ||
            !valid(r.batch, 8) || !r.numerator || !r.denominator || !valid(r.tw, 4096) ||
            !valid(r.th, 4096) || !valid(r.floats, 65536) || !valid(r.sourceBytes, 1 << 20) ||
            !(r.shutter >= 0 && r.shutter <= 1 && r.rampStart < r.rampEnd))
            fail(@"Invalid render request");
        // Optional cubic mip chain. Keep the original 2D wire layout.
        if (volume && (r.channels != 3 || r.tw != r.th || r.tw > 256 ||
                       (r.tw & (r.tw - 1)) || r.floats % 4))
            fail(@"Invalid volume request");
        std::vector<char> source(r.sourceBytes);
        std::vector<uint8_t> texels(r.tw * r.th * (volume ? r.tw : 1));
        readBytes(source.data(), source.size());
        readBytes(texels.data(), texels.size());
        auto data = [device newBufferWithLength:r.floats * sizeof(float)
                                        options:MTLResourceStorageModeShared];
        if (!data)
            fail(@"Buffer allocation failed");
        readBytes(data.contents, data.length);
        if (getchar() != EOF)
            fail(@"Unexpected request payload");
        auto desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatR8Unorm
                                                                       width:r.tw
                                                                      height:r.th
                                                                   mipmapped:NO];
        if (volume) {
            desc.textureType = MTLTextureType3D;
            desc.depth = r.tw;
            desc.mipmapLevelCount = 1 + int(std::log2(r.tw));
        }
        desc.storageMode = MTLStorageModeShared;
        auto texture = [device newTextureWithDescriptor:desc];
        if (!texture)
            fail(@"Texture allocation failed");
        auto queue = [device newCommandQueue];
        if (volume) {
            [texture replaceRegion:MTLRegionMake3D(0, 0, 0, r.tw, r.th, r.tw)
                       mipmapLevel:0 slice:0 withBytes:texels.data()
                       bytesPerRow:r.tw bytesPerImage:r.tw * r.th];
            auto cmd = [queue commandBuffer];
            auto blit = [cmd blitCommandEncoder];
            if (!blit)
                fail(@"Cannot encode mip chain");
            [blit generateMipmapsForTexture:texture];
            [blit endEncoding];
            [cmd commit];
            [cmd waitUntilCompleted];
            if (cmd.status != MTLCommandBufferStatusCompleted)
                fail(cmd.error.localizedDescription);
        } else {
            [texture replaceRegion:MTLRegionMake2D(0, 0, r.tw, r.th)
                       mipmapLevel:0
                         withBytes:texels.data()
                       bytesPerRow:r.tw];
        }
        NSError* error = nil;
        NSString* code = [[NSString alloc] initWithBytes:source.data()
                                                  length:source.size()
                                                encoding:NSUTF8StringEncoding];
        if (!code)
            fail(@"Invalid shader encoding");
        auto library = [device newLibraryWithSource:code options:options error:&error];
        if (!library)
            fail(error.localizedDescription);
        auto kernel = [library newFunctionWithName:@"render"];
        if (!kernel)
            fail(@"Missing render kernel");
        auto pipeline = [device newComputePipelineStateWithFunction:kernel error:&error];
        if (!pipeline)
            fail(error.localizedDescription);
        auto rgb = [device newBufferWithLength:r.width * r.height * r.channels * sizeof(float)
                                       options:MTLResourceStorageModeShared];
        if (!queue || !rgb)
            fail(@"Cannot allocate queue or framebuffer");

        // Center exposure in the absolute frame. Subtract cue origin before narrowing.
        double dt = double(r.denominator) / r.numerator;
        double start = (r.frame + .5 * (1 - r.shutter)) * dt;
        double span = r.rampEnd - r.rampStart;
        Pass p{r.width,
               r.height,
               r.frame,
               r.seed,
               0,
               0,
               r.spp,
               r.floats,
               float(start),
               float(dt * r.shutter),
               float(r.camera),
               float((start - r.rampStart) / span),
               float(dt * r.shutter / span),
               r.bounces};
        double gpu = 0;
        for (; p.first < p.spp; p.first += r.batch) {
            @autoreleasepool {
                p.count = std::min(r.batch, p.spp - p.first);
                auto cmd = [queue commandBuffer];
                auto enc = [cmd computeCommandEncoder];
                if (!enc)
                    fail(@"Cannot encode pass");
                [enc setComputePipelineState:pipeline];
                [enc setBuffer:rgb offset:0 atIndex:0];
                [enc setBytes:&p length:sizeof p atIndex:1];
                [enc setBuffer:data offset:0 atIndex:2];
                [enc setTexture:texture atIndex:0];
                [enc dispatchThreads:MTLSizeMake(r.width, r.height, 1)
                    threadsPerThreadgroup:MTLSizeMake(16, 8, 1)];
                [enc endEncoding];
                [cmd commit];
                [cmd waitUntilCompleted];
                if (cmd.status != MTLCommandBufferStatusCompleted)
                    fail(cmd.error.localizedDescription);
                gpu += cmd.GPUEndTime - cmd.GPUStartTime;
            }
        }
        if (getenv("CORE_TIMING"))
            fprintf(stderr, "GPU %.6f\n", gpu);
        if (fwrite(rgb.contents, 1, rgb.length, stdout) != rgb.length || fflush(stdout))
            fail(@"RGB write failed");
    }
}
