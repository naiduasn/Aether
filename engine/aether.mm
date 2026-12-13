#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include "aether.hpp"
#include <array>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <stdexcept>
#include <string>

namespace aether {
namespace {
// Keep in sync with Config in base.metal.
struct Config {
    unsigned w, h;
    float time;
    int frame, sampleID, samples;
};
static_assert(sizeof(Config) == 24);
constexpr int levels = 6;
using Pipeline = id<MTLComputePipelineState>;
using Clock = std::chrono::steady_clock;

long number(const char* input, long min, long max) {
    char* end;
    long value = strtol(input, &end, 10);
    if (end == input || *end || value < min || value > max)
        throw std::invalid_argument(std::string("Invalid argument ") + input);
    return value;
}

id<MTLLibrary> compileShaders(id<MTLDevice> device, const Scene& spec) {
    NSMutableString* code = [NSMutableString string];
    auto append = [&](const char* path) {
        NSError* error = nil;
        NSString* source = [NSString stringWithContentsOfFile:@(path)
                                                     encoding:NSUTF8StringEncoding
                                                        error:&error];
        if (!source)
            throw std::runtime_error(error.localizedDescription.UTF8String);
        [code appendFormat:@"\n#line 1 \"%s\"\n%@\n", path, source];
    };
    append("engine/base.metal");
    for (auto path : spec.shaders)
        append(path);
    append("engine/sample.metal");
    append("engine/finish.metal");
    NSError* error = nil;
    auto library = [device newLibraryWithSource:code options:nil error:&error];
    if (!library)
        throw std::runtime_error(error.localizedDescription.UTF8String);
    return library;
}

int run(int argc, char** argv, const Scene& spec) {
    if (argc != 6 && argc != 7) {
        fprintf(stderr,
                "Usage: %s width firstFrame endExclusive samples output.rgba|- [shutterFraction]\n",
                argv[0]);
        return 2;
    }
    if (!spec.aspectWidth || !spec.aspectHeight || !spec.fps || !spec.dataBytes ||
        spec.dataBytes > 4096)
        throw std::invalid_argument("Invalid scene dimensions, frame rate or sample data size");
    unsigned w = number(argv[1], 64, 16384);
    double hRounded = 2 * std::round(double(w) * spec.aspectHeight / spec.aspectWidth / 2);
    if (hRounded < 64 || hRounded > 16384)
        throw std::invalid_argument("Render height must be between 64 and 16384 pixels");
    unsigned h = static_cast<unsigned>(hRounded);
    int start = number(argv[2], 0, 10000000);
    int end = number(argv[3], start + 1, 10000001);
    int samples = number(argv[4], 1, 128);
    float shutter = .48f;
    if (argc == 7) {
        char* tail;
        shutter = strtof(argv[6], &tail);
        if (tail == argv[6] || *tail || !std::isfinite(shutter) || shutter < 0 || shutter > 1)
            throw std::invalid_argument("Shutter must be between 0 and 1");
    }

    auto device = MTLCreateSystemDefaultDevice();
    if (!device)
        throw std::runtime_error("A Metal GPU is required");
    auto queue = [device newCommandQueue];
    auto library = compileShaders(device, spec);
    auto pipeline = [&](NSString* name) {
        auto fn = [library newFunctionWithName:name];
        if (!fn)
            throw std::runtime_error("Missing kernel");
        NSError* error = nil;
        auto pipe = [device newComputePipelineStateWithFunction:fn error:&error];
        if (!pipe)
            throw std::runtime_error(error.localizedDescription.UTF8String);
        return pipe;
    };
    Pipeline scene = pipeline(@"scene"), down = pipeline(@"down"), finish = pipeline(@"finish");
    std::array<id<MTLTexture>, levels + 1> textures;
    for (int i = 0; i <= levels; i++) {
        auto desc =
            [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA16Float
                                                               width:w >> i
                                                              height:h >> i
                                                           mipmapped:NO];
        desc.usage = MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite;
        desc.storageMode = MTLStorageModePrivate;
        textures[i] = [device newTextureWithDescriptor:desc];
        if (!textures[i])
            throw std::runtime_error("Could not allocate Metal texture");
    }
    const size_t bytes = size_t(w) * h * 4;
    auto rgba = [device newBufferWithLength:bytes options:MTLResourceStorageModeShared];
    if (!queue || !rgba)
        throw std::runtime_error("Could not allocate Metal resources");

    FILE* raw = !strcmp(argv[5], "-") ? stdout : fopen(argv[5], "wb");
    if (!raw)
        throw std::runtime_error("Could not open output file");
    auto epoch = Clock::now();
    fprintf(stderr, "%s, %ux%u, %u fps\n", device.name.UTF8String, w, h, spec.fps);
    for (int frame = start; frame < end; frame++) {
        @autoreleasepool {
            Config config{w, h, 0.f, frame, 0, samples};
            auto cmd = [queue commandBuffer];
            auto dispatch = [&](Pipeline pipe, int first, int count) {
                auto encoder = [cmd computeCommandEncoder];
                [encoder setComputePipelineState:pipe];
                [encoder setBytes:&config length:sizeof(config) atIndex:0];
                if (pipe == scene) {
                    alignas(16) unsigned char data[4096] = {};
                    if (spec.sample)
                        spec.sample(config.time, data);
                    [encoder setBytes:data length:spec.dataBytes atIndex:1];
                }
                if (pipe == finish)
                    [encoder setBuffer:rgba offset:0 atIndex:1];
                for (int j = 0; j < count; j++)
                    [encoder setTexture:textures[first + j] atIndex:j];
                int dest = first + (pipe == down);
                [encoder dispatchThreads:MTLSizeMake(w >> dest, h >> dest, 1)
                    threadsPerThreadgroup:MTLSizeMake(16, 8, 1)];
                [encoder endEncoding];
            };
            for (int s = 0; s < samples; ++s) {
                config.sampleID = s;
                config.time =
                    (frame + .5f) / spec.fps + ((s + .5f) / samples - .5f) * shutter / spec.fps;
                dispatch(scene, 0, 1);
            }
            for (int i = 0; i < levels; ++i)
                dispatch(down, i, 2);
            dispatch(finish, 0, levels + 1);
            [cmd commit];
            [cmd waitUntilCompleted];
            if (!cmd || cmd.status != MTLCommandBufferStatusCompleted) {
                NSLog(@"Metal command failed: %@", cmd.error);
                return 3;
            }
            if (fwrite(rgba.contents, 1, bytes, raw) != bytes)
                throw std::runtime_error("Frame write failed");
            if (frame == start || frame == end - 1 || frame % spec.fps == 0) {
                double elapsed = std::chrono::duration<double>(Clock::now() - epoch).count();
                fprintf(stderr, "Frame %d/%d  %.2fs  %.1f fps\n", frame + 1, end, elapsed,
                        (frame - start + 1) / elapsed);
            }
        }
    }
    return fclose(raw) == 0 ? 0 : 4;
}
} // namespace

int render(int argc, char** argv, const Scene& spec) {
    @autoreleasepool {
        try {
            return run(argc, argv, spec);
        } catch (const std::exception& error) {
            fprintf(stderr, "Aether: %s\n", error.what());
            return 1;
        }
    }
}
} // namespace aether
