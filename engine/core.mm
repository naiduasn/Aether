#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <algorithm>
#include <cmath>
#include <chrono>
#include <cstdio>
#include <thread>
#include <unistd.h>
#include <vector>

// Private little-endian pipe from core.py. One immutable snapshot per request.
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

static void readBytes(FILE* input, void* dst, size_t size) {
    if (fread(dst, 1, size, input) != size)
        fail(@"Short render request");
}

// One bounded working set per lane. A join alternates two shaders.
static void serve(id<MTLDevice> device, MTLCompileOptions* options, bool volume,
                  bool stream, FILE* input, FILE* output) {
    auto queue = [device newCommandQueue];
    if (!queue)
        fail(@"Queue allocation failed");
    id<MTLBuffer> data = nil, rgb = nil;
    id<MTLTexture> texture = nil;
    id<MTLComputePipelineState> pipelines[2] = {};
    std::vector<char> shaders[2];
    std::vector<uint8_t> previous;
    unsigned next = 0;
    do @autoreleasepool {
        uint64_t ticket = 0;
        if (stream) {
            auto n = fread(&ticket, 1, sizeof ticket, input);
            if (!n && feof(input))
                return;
            if (n != sizeof ticket || !ticket)
                fail(@"Invalid request ticket");
        }
        Request r;
        readBytes(input, &r, sizeof r);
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
        readBytes(input, source.data(), source.size());
        readBytes(input, texels.data(), texels.size());
        using Clock = std::chrono::steady_clock;
        auto setup = Clock::now();
        bool newData = !data || data.length != r.floats * sizeof(float);
        if (newData)
            data = [device newBufferWithLength:r.floats * sizeof(float)
                                        options:MTLResourceStorageModeShared];
        if (!data)
            fail(@"Buffer allocation failed");
        readBytes(input, data.contents, data.length);
        if (!stream && getc(input) != EOF)
            fail(@"Unexpected request payload");
        bool upload = !texture || texture.width != r.tw || texture.height != r.th ||
                      previous != texels;
        if (upload) {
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
            texture = [device newTextureWithDescriptor:desc];
            if (!texture)
                fail(@"Texture allocation failed");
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
            previous.swap(texels);
        }
        unsigned index = 0;
        while (index < 2 && shaders[index] != source)
            ++index;
        bool compile = index == 2;
        if (compile) {
            index = next;
            next ^= 1;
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
            pipelines[index] = [device newComputePipelineStateWithFunction:kernel error:&error];
            if (!pipelines[index])
                fail(error.localizedDescription);
            shaders[index].swap(source);
        }
        auto pipeline = pipelines[index];
        size_t bytes = r.width * r.height * r.channels * sizeof(float);
        bool newRGB = !rgb || rgb.length != bytes;
        if (newRGB)
            rgb = [device newBufferWithLength:bytes
                                       options:MTLResourceStorageModeShared];
        if (!rgb)
            fail(@"Cannot allocate queue or framebuffer");

        double seconds = std::chrono::duration<double>(Clock::now() - setup).count();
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
        if (stream) {
            struct Reply {
                uint64_t ticket, bytes;
                double gpu, setup;
                uint32_t compiled, uploaded, data, rgb;
            } reply{ticket, bytes, gpu, seconds, compile, upload, newData, newRGB};
            static_assert(sizeof reply == 48);
            if (fwrite(&reply, sizeof reply, 1, output) != 1)
                fail(@"Reply failed");
        } else if (getenv("CORE_TIMING")) {
            fprintf(stderr, "GPU %.6f\n", gpu);
            if (getenv("CORE_SETUP"))
                fprintf(stderr, "SETUP %.9f\n", seconds);
        }
        if (fwrite(rgb.contents, 1, bytes, output) != bytes || fflush(output))
            fail(@"RGB write failed");
    } while (stream);
}

static MTLCompileOptions* compileOptions() {
    auto options = [MTLCompileOptions new];
    options.mathMode = MTLMathModeSafe;
    options.languageVersion = MTLLanguageVersion3_2;
    return options;
}

int main(int argc, char** argv) {
    @autoreleasepool {
        auto device = MTLCreateSystemDefaultDevice();
        if (!device)
            fail(@"Metal required");
        auto options = compileOptions();
        printf("%s MSL=%lu math=%ld clang=%s flags=%s\n", device.name.UTF8String,
               (unsigned long)options.languageVersion, (long)options.mathMode,
               __clang_version__, CORE_FLAGS);
        if (argc == 2 && !strcmp(argv[1], "--identity"))
            return 0;
        bool volume = argc == 2 && !strcmp(argv[1], "--volume");
        bool stream = argc >= 2 && argc <= 4 && !strcmp(argv[1], "--stream-volume");
        if (argc != 1 && !volume && !stream)
            fail(@"Unknown texture mode");
        fflush(stdout);
        // Extra sockets belong to independent lanes of the same host. No
        // mutable GPU resource or FILE is shared between encoding threads.
        std::vector<std::thread> lanes;
        for (int i = 2; i < argc; ++i) {
            int fd = atoi(argv[i]);
            if (fd < 3)
                fail(@"Invalid lane descriptor");
            lanes.emplace_back([device, fd] {
                @autoreleasepool {
                    FILE* input = fdopen(fd, "r");
                    FILE* output = fdopen(dup(fd), "w");
                    if (!input || !output)
                        fail(@"Cannot open lane");
                    serve(device, compileOptions(), true, true, input, output);
                    fclose(input);
                    fclose(output);
                }
            });
        }
        serve(device, options, volume || stream, stream, stdin, stdout);
        for (auto& lane : lanes)
            lane.join();
    }
}
