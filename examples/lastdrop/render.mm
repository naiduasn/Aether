#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include "path.hpp"
#include <cstring>
#include <cstdio>
#include <random>
#include <vector>

using namespace drop;
struct Float4 {
    float x, y, z, w;
    Float4(Vec v, double last) : x(v.x), y(v.y), z(v.z), w(last) {}
};
struct Params {
    Float4 eye, forward, water, source;
};
struct Object {
    Vec centre;
    double size, kind;
};

static std::vector<Object> landscape() {
    std::vector<Object> scene;
    std::mt19937 rng(729);
    auto rand01 = [&]() { return rng() / 4294967296.; };
    for (int i = 0; i < 4000; ++i) {
        double z = -12 + 380 * pow(rand01(), 2);
        double bank = 2.6 * sin(z * .12) + .025 * z * sin(z * .006);
        double side = i % 2 ? 1 : -1;
        double x = bank + side * (2.1 + .028 * std::max(0., z) + rand01() * 9);
        double h = (.6 + rand01() * 2.5) * (1 + .008 * std::max(z, 0.));
        scene.push_back({{x, h * .45, z}, h * .55, 2 + rand01()});
    }
    for (int i = 0; i < 500; ++i) {
        double z = -3 + 35 * pow(rand01(), 2);
        double x = 2.6 * sin(z * .12) + (i % 2 ? 1 : -1) * (.36 + rand01() * 2.2);
        double r = (.045 + .18 * rand01()) * std::min(1., fabs(x) * .48);
        scene.push_back({{x, 0, z}, r, 1 + rand01()});
    }
    for (int i = 0; i < 175; ++i) {
        double x = (rand01() - .5) * 32000, z = rand01() * 24000 - 6500;
        if (fabs(x) < 1200 && z < 3200)
            continue;
        double y = 1600 + rand01() * 800, r = 180 + rand01() * 530;
        for (int j = 0; j < 12; ++j)
            scene.push_back({{x + (rand01() - .5) * r * 3, y + rand01() * r * .44,
                              z + (rand01() - .5) * r * 1.6},
                             r * (.28 + .55 * rand01()),
                             3.});
    }
    // Leave a clear flight corridor through the canopy and cloud bank.
    std::vector<Vec> flight;
    for (int i = 20 * fps; i < 46 * fps; ++i)
        flight.push_back(evaluate((i + .5) / fps).camera.eye - pole);
    scene.erase(std::remove_if(scene.begin(), scene.end(),
                               [&](Object o) {
                                   if (o.kind < 2.)
                                       return false;
                                   for (auto eye : flight) {
                                       Vec d = o.centre - eye;
                                       double r = o.size * (o.kind >= 3. ? 1.3 : 1.5);
                                       if (d.x * d.x + d.y * d.y + d.z * d.z < r * r)
                                           return true;
                                   }
                                   return false;
                               }),
                scene.end());
    return scene;
}

static void fail(NSString* message) {
    fprintf(stderr, "%s\n", (message ?: @"Metal failure").UTF8String);
    exit(1);
}

int main(int argc, char** argv) {
    @autoreleasepool {
        bool control = argc == 6 && !strcmp(argv[5], "--world-float");
        bool airPairs = argc == 6 && !strcmp(argv[5], "--atmosphere-pairs");
        bool pairs = airPairs || (argc == 6 && !strcmp(argv[5], "--boundary-pairs"));
        bool tracked = argc == 6 && !strcmp(argv[5], "--tracked");
        bool atmosphere = tracked || airPairs || (argc == 6 && !strcmp(argv[5], "--atmosphere"));
        if (argc != 5 && !control && !pairs && !atmosphere)
            return 1;
        int first = atoi(argv[1]), end = atoi(argv[2]), stride = atoi(argv[3]);
        if (first < 0 || end > frames || end <= first || stride < 1 || stride > frames)
            return 1;
        FILE* trace = fopen(argv[4], "w");
        if (!trace)
            return 1;
        auto device = MTLCreateSystemDefaultDevice();
        NSError* err = nil;
        auto code = [NSString stringWithContentsOfFile:atmosphere ? @"flight.metal" : @"world.metal"
                                              encoding:NSUTF8StringEncoding
                                                 error:&err];
        if (!device || !code)
            fail(err.localizedDescription);
        auto lib = [device newLibraryWithSource:code options:nil error:&err];
        if (!lib)
            fail(err.localizedDescription);
        auto pipeline =
            [device newComputePipelineStateWithFunction:[lib newFunctionWithName:@"picture"]
                                                  error:&err];
        if (!pipeline)
            fail(err.localizedDescription);
        auto queue = [device newCommandQueue];
        auto buffer = [&](size_t n) {
            auto b = [device newBufferWithLength:n options:MTLResourceStorageModeShared];
            if (!b)
                fail(@"allocation failed");
            return b;
        };
        auto output = buffer(960 * 402 * 4);
        id<MTLTexture> volume = nil;
        if (atmosphere) {
            constexpr int side = 128;
            auto data = [NSData dataWithContentsOfFile:@"noise.bin"];
            if (data.length != side * side * side)
                fail(@"invalid noise volume");
            auto desc = [MTLTextureDescriptor new];
            desc.textureType = MTLTextureType3D;
            desc.pixelFormat = MTLPixelFormatR8Unorm;
            desc.width = desc.height = desc.depth = side;
            desc.mipmapLevelCount = 8;
            desc.storageMode = MTLStorageModeShared;
            volume = [device newTextureWithDescriptor:desc];
            if (!volume)
                fail(@"noise allocation failed");
            [volume replaceRegion:MTLRegionMake3D(0, 0, 0, side, side, side)
                      mipmapLevel:0 slice:0 withBytes:data.bytes
                      bytesPerRow:side bytesPerImage:side * side];
            auto cmd = [queue commandBuffer];
            auto blit = [cmd blitCommandEncoder];
            [blit generateMipmapsForTexture:volume];
            [blit endEncoding];
            [cmd commit];
            [cmd waitUntilCompleted];
            if (cmd.status != MTLCommandBufferStatusCompleted)
                fail(cmd.error.localizedDescription);
        }
        auto scene = atmosphere ? std::vector<Object>{} : landscape();
        auto objects = buffer(std::max(size_t(1), scene.size()) * 2 * sizeof(Float4));
        constexpr int cols = 60, rows = 26;
        auto offsets = buffer((cols * rows + 1) * 4);
        std::vector<std::vector<unsigned>> tiles(cols * rows);
        if (pairs && stride != 1)
            return 1;
        int copies = pairs ? 2 : 1;
        for (int pass = first * copies; pass < end * copies; pass += stride)
            @autoreleasepool {
                int frame = pass / copies;
                double t = (frame + .5) / fps;
                auto [c, source] = evaluate(control ? double(float(t)) : t);
                if (tracked)
                    track(c, t);
                Space local(c);
                if (pairs) {
                    // Same shutter and scene twice. Only the snapped grid changes.
                    if (!frame)
                        continue;
                    Space previous(evaluate((frame - .5) / fps).camera);
                    auto delta = previous.origin - local.origin;
                    if (delta.x == 0 && delta.y == 0 && delta.z == 0)
                        continue;
                    if (pass % 2)
                        local = previous;
                }
                if (control)
                    local.origin = {};
                Params p{{c.eye - local.origin, c.focus},
                         {c.forward, c.exposure},
                         {pole - local.origin, focal},
                         {source - local.origin, t}};
                Vec f = c.forward;
                double n = hypot(f.x, f.z);
                Vec right{f.z / n, 0, -f.x / n}, up{right.z * f.y, n, -right.x * f.y};
                for (auto& tile : tiles)
                    tile.clear();
                unsigned count = 0;
                for (auto o : scene) {
                    Vec d = (pole - c.eye) + o.centre;
                    auto dot = [&](Vec a) { return a.x * d.x + a.y * d.y + a.z * d.z; };
                    // Include the soft footprint below stones and trees.
                    double z = dot(f), r = o.size * (o.kind < 3. ? 1.55 : 1.);
                    if (z + r <= 0 || r * 960 * focal < .35 * (z - r))
                        continue;
                    // Project a conservative camera-aligned box, including near-plane straddlers.
                    auto bound = [&](double x, double sign, int centre, int limit) {
                        double edge = x + sign * r;
                        double depth = edge * sign > 0 ? z - r : z + r;
                        double v = depth <= 0 ? sign * limit * 16 : edge * 960 * focal / depth;
                        return int(std::clamp(floor((centre + v) / 16), -1., double(limit)));
                    };
                    int l = bound(dot(right), -1, 480, cols), h = bound(dot(right), 1, 480, cols);
                    int a = bound(-dot(up), -1, 201, rows), b = bound(-dot(up), 1, 201, rows);
                    if (l == cols || a == rows || h < 0 || b < 0)
                        continue;
                    l = std::max(l, 0);
                    a = std::max(a, 0);
                    auto dst = static_cast<Float4*>(objects.contents);
                    dst[2 * count] = Float4((pole - local.origin) + o.centre, o.size);
                    dst[2 * count + 1] = Float4({}, o.kind);
                    for (int y = a; y <= std::min(b, rows - 1); ++y)
                        for (int x = l; x <= std::min(h, cols - 1); ++x)
                            tiles[y * cols + x].push_back(count);
                    ++count;
                }
                std::vector<unsigned> list;
                auto start = static_cast<unsigned*>(offsets.contents);
                for (auto& tile : tiles) {
                    *start++ = unsigned(list.size());
                    list.insert(list.end(), tile.begin(), tile.end());
                }
                *start = unsigned(list.size());
                auto indices = buffer(std::max(size_t(4), list.size() * 4));
                if (!list.empty())
                    memcpy(indices.contents, list.data(), list.size() * 4);
                auto cmd = [queue commandBuffer];
                auto enc = [cmd computeCommandEncoder];
                if (!enc)
                    fail(@"encode failure");
                [enc setComputePipelineState:pipeline];
                [enc setBuffer:output offset:0 atIndex:0];
                [enc setBytes:&p length:sizeof p atIndex:1];
                [enc setBuffer:objects offset:0 atIndex:2];
                [enc setBuffer:offsets offset:0 atIndex:3];
                [enc setBuffer:indices offset:0 atIndex:4];
                if (volume)
                    [enc setTexture:volume atIndex:0];
                [enc dispatchThreads:MTLSizeMake(960, 402, 1)
                    threadsPerThreadgroup:MTLSizeMake(16, 8, 1)];
                [enc endEncoding];
                [cmd commit];
                [cmd waitUntilCompleted];
                if (cmd.status != MTLCommandBufferStatusCompleted)
                    fail(cmd.error.localizedDescription);
                fprintf(trace, "%d %.17g %.17g %.17g ", frame, local.origin.x, local.origin.y,
                        local.origin.z);
                for (auto v : {p.eye, p.forward, p.water, p.source})
                    fprintf(trace, "%.17g %.17g %.17g %.17g ", v.x, v.y, v.z, v.w);
                fprintf(trace, "\n");
                if (fwrite(output.contents, 1, output.length, stdout) != output.length)
                    return 1;
            }
        return fclose(trace) != 0 || fflush(stdout) != 0;
    }
}
