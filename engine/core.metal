#include <metal_stdlib>
using namespace metal;

struct Pass {
    uint width, height, frame, seed, first, count, spp, floats;
    float seconds, exposureSeconds, camera, phase, phaseStep;
    uint bounces;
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
    uint bounces;
};

float random01(Sample s, uint dimension) {
    uint4 bits = block(uint4(s.pixel,s.frame,s.index,dimension/4), uint2(s.seed,0));
    return float(bits[dimension%4] >> 8) * 0x1p-24f;
}

#ifdef RADIANCE
struct Surface { float3 rgb, albedo, normal; };
Surface transport(Sample s, device const float* data, uint count);
constant uint planes = 9, red = 5;
#else
constant uint planes = 3, red = 2;
float3 shade(Sample s, texture2d<float> texture, device const float* data, uint count);

#endif

kernel void render(device float* out [[buffer(0)]], constant Pass& p [[buffer(1)]],
#ifdef CORE_VOLUME
                   constant CORE_PARAMS& data [[buffer(2)]], texture3d<float> tex [[texture(0)]],
#else
                   device const float* data [[buffer(2)]], texture2d<float> tex [[texture(0)]],
#endif
                   uint2 pos [[thread_position_in_grid]]) {
    uint pixel = pos.y*p.width + pos.x;
    // Planar B,G,R within each scanline, matching the lossless file layout.
    uint i = pos.y*planes*p.width + pos.x;
    float3 sum = 0;
    if (p.first) sum = float3(out[i+red*p.width],out[i+p.width],out[i]);
#ifdef RADIANCE
    float3 normal = 0, albedo = 0;
    if (p.first) {
        normal = float3(out[i+2*p.width], out[i+3*p.width], out[i+4*p.width]);
        albedo = float3(out[i+8*p.width], out[i+7*p.width], out[i+6*p.width]);
    }
#endif
    for (uint j = p.first; j < p.first+p.count; ++j) {
        Sample s = {pixel,p.frame,j,p.seed,0,0,0,p.camera,p.bounces};
        float t = random01(s,2);
        s.seconds = p.seconds + t*p.exposureSeconds;
        s.ramp = smoothstep(0.f,1.f,p.phase+t*p.phaseStep);
        s.uv = (float2(pos)+float2(random01(s,0),random01(s,1)) -
                .5*float2(p.width,p.height))/float(p.height);
#ifdef RADIANCE
        Surface hit = transport(s,data,p.floats);
        normal += hit.normal;
        albedo += hit.albedo;
        sum += hit.rgb;
#elif defined(CORE_VOLUME)
        sum += shadeVolume(data, tex, s.uv * (float(p.height) / p.width));
#else
        sum += shade(s,tex,data,p.floats);
#endif
    }
    if (p.first+p.count == p.spp) sum /= float(p.spp);
#ifdef RADIANCE
    float scale = p.first+p.count == p.spp ? 1.f/p.spp : 1.f;
    for (uint k = 0; k < 3; ++k) {
        out[i+(2+k)*p.width] = normal[k]*scale;
        out[i+(8-k)*p.width] = albedo[k]*scale;
    }
#endif
    out[i] = sum.b;
    out[i+p.width] = sum.g;
    out[i+red*p.width] = sum.r;
}
