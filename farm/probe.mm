#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

int main() {
    @autoreleasepool {
        auto device = MTLCreateSystemDefaultDevice();
        if (!device) {
            fprintf(stderr, "no default Metal device\n");
            return 1;
        }
        NSError* error = nil;
        NSString* source = @"#include <metal_stdlib>\n"
                            "kernel void check(device uint* out [[buffer(0)]], "
                            "uint i [[thread_position_in_grid]]) { out[i] = i * i + 1; }";
        auto library = [device newLibraryWithSource:source options:nil error:&error];
        auto function = [library newFunctionWithName:@"check"];
        auto pipeline = function ? [device newComputePipelineStateWithFunction:function error:&error] : nil;
        if (!pipeline) {
            NSLog(@"Metal probe compilation failed: %@", error);
            return 1;
        }
        constexpr unsigned count = 16;
        auto output = [device newBufferWithLength:count * sizeof(uint32_t)
                                          options:MTLResourceStorageModeShared];
        auto queue = [device newCommandQueue];
        auto command = [queue commandBuffer];
        auto encoder = [command computeCommandEncoder];
        if (!output || !encoder) {
            fprintf(stderr, "Metal allocation failed\n");
            return 1;
        }
        [encoder setComputePipelineState:pipeline];
        [encoder setBuffer:output offset:0 atIndex:0];
        [encoder dispatchThreadgroups:MTLSizeMake(1, 1, 1)
                threadsPerThreadgroup:MTLSizeMake(count, 1, 1)];
        [encoder endEncoding];
        [command commit];
        [command waitUntilCompleted];
        if (command.status != MTLCommandBufferStatusCompleted) {
            NSLog(@"Metal dispatch failed: %@", command.error);
            return 1;
        }
        auto values = static_cast<const uint32_t*>(output.contents);
        for (unsigned i = 0; i < count; ++i) {
            if (values[i] != i * i + 1) {
                fprintf(stderr, "Metal readback mismatch at %u\n", i);
                return 1;
            }
        }
        puts(device.name.UTF8String);
    }
}
