#include <metal_stdlib>
using namespace metal;

struct Pass {
    uint width, height, frame, seed, first, count, spp, floats;
    float seconds, exposureSeconds, camera, phase, phaseStep;
};

// Philox4x32-10. Separate counter lanes prevent adjacent pixels walking
// the same sequence at different offsets. Four dimensions per block.
uint4 block(uint4 c, uint2 key) {
    for (int round = 0; round < 10; ++round) {
        uint a = 0xd2511f53u, b = 0xcd9e8d57u;
        c = uint4(mulhi(b,c.z)^c.y^key.x, b*c.z, mulhi(a,c.x)^c.w^key.y, a*c.x);
        key += uint2(0x9e3779b9u, 0xbb67ae85u);
    }
    return c;
}

struct Sample {
    uint pixel, frame, index, seed;
    float2 uv;
    float seconds, ramp, camera;
};

float random01(Sample s, uint dimension) {
    uint4 bits = block(uint4(s.pixel,s.frame,s.index,dimension/4), uint2(s.seed,0));
    return float(bits[dimension%4] >> 8) * 0x1p-24f;
}

float3 shade(Sample s, texture2d<float> texture, device const float* data, uint count);

kernel void render(device float* out [[buffer(0)]], constant Pass& p [[buffer(1)]],
                   device const float* data [[buffer(2)]], texture2d<float> tex [[texture(0)]],
                   uint2 pos [[thread_position_in_grid]]) {
    uint pixel = pos.y*p.width + pos.x;
    // Planar B,G,R within each scanline, matching the lossless file layout.
    uint i = pos.y*3*p.width + pos.x;
    float3 sum = 0;
    if (p.first) sum = float3(out[i+2*p.width],out[i+p.width],out[i]);
    for (uint j = p.first; j < p.first+p.count; ++j) {
        Sample s = {pixel,p.frame,j,p.seed,0,0,0,p.camera};
        float t = random01(s,2);
        s.seconds = p.seconds + t*p.exposureSeconds;
        s.ramp = smoothstep(0.f,1.f,p.phase+t*p.phaseStep);
        s.uv = (float2(pos)+float2(random01(s,0),random01(s,1)) -
                .5*float2(p.width,p.height))/float(p.height);
        sum += shade(s,tex,data,p.floats);
    }
    if (p.first+p.count == p.spp) sum /= float(p.spp);
    out[i] = sum.b;
    out[i+p.width] = sum.g;
    out[i+2*p.width] = sum.r;
}
