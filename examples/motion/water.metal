// The pressure front travels from first contact. Strength builds while
// the bead submerges, and the packet broadens over the first few frames.
float2 packet(float r, float t) {
    float width = mix(.00044, .0024, smoothstep(0., .19, t)) + .003 * t;
    float a = (r - .073 * t) / width;
    float gain = smoothstep(0., 2.4 / 24., t) * (1. - smoothstep(4., 6., t));
    return float2(a, gain * exp(-.38 * a * a) * (1. - smoothstep(2.5, 3.1, abs(a))));
}

float3 ripple(float3 n, float2 q, float time) {
#ifdef CONTROL
    time = 0.;
#endif
    float t = time - touch;
    if (t <= 0. || t >= 6.)
        return n;
    float2 v = q - strike * .001;
    float r = length(v);
    float2 wave = packet(r, t);
    if (wave.y == 0.)
        return n;
    float slope = .39 * cos(3.7 * wave.x) * wave.y * exp(-.78 * t);
    return normalize(n + float3(v.x, 0, v.y) * (slope / max(.0001, r)));
}

float3 waterGlint(float3 reflected, float2 q, float time) {
#ifdef CONTROL
    time = 0.;
#endif
    float t = time - touch;
    if (t <= 0. || t >= 6.)
        return 0.;
    float2 wave = packet(length(q - strike * .001), t);
    return wave.y * exp(-.87 * t) *
           (float3(.94, .85, .62) * pow(saturate(dot(reflected, sun)), 32.) +
            float3(.095, .14, .16) * pow(.5 + .5 * cos(wave.x * 3.7), 4.));
}
