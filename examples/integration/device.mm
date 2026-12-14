#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

int main() {
    @autoreleasepool {
        auto device = MTLCreateSystemDefaultDevice();
        if (!device)
            return 1;
        printf("%s %llu\n", device.name.UTF8String, (unsigned long long)device.registryID);
    }
}
