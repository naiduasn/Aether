#include <metal_stdlib>
using namespace metal;
struct Config {
    uint w, h;
    float time;
    int frame, sampleID, samples;
};
constant float PI = 3.14159265, TAU = 6.28318531;
float sq(float x) { return x * x; }
float sat(float x) { return saturate(x); }
float ss(float a, float b, float x) {
    float t = sat((x - a) / (b - a));
    return t * t * (3. - 2. * t);
}
float2 rot(float2 p, float a) {
    return float2(cos(a) * p.x - sin(a) * p.y, sin(a) * p.x + cos(a) * p.y);
}
float hash(float2 p) {
    float3 p3 = fract(p.xyx * float3(.1031, .1030, .0973));
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}
float2 hash2(float2 p) {
    float3 p3 = fract(p.xyx * float3(.1031, .1030, .0973));
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.xx + p3.yz) * p3.zy);
}
float noise(float2 p) {
    float2 i = floor(p), f = fract(p);
    f = f * f * (3. - 2. * f);
    return mix(mix(hash(i), hash(i + float2(1, 0)), f.x),
               mix(hash(i + float2(0, 1)), hash(i + 1.), f.x), f.y);
}
float fb(float2 p, int count = 5) {
    float r = 0., a = .5;
    for (int i = 0; i < count; i++) {
        r += noise(p) * a;
        p = float2(p.x * 1.63 - p.y * 1.22, p.y * 1.63 + p.x * 1.22) + 7.82;
        a *= .5;
    }
    return r;
}
float ridge(float2 p, int count = 6) {
    float r = 0., a = .5;
    for (int i = 0; i < count; i++) {
        float j = abs(2. * noise(p) - 1.);
        r += j * a;
        p = rot(p, 1.1) * 2.03 + 11.7;
        a *= .52;
    }
    return r;
}
