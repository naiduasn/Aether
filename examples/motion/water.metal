float3 ripple(float3 n, float2 q, float time) {
#ifdef CONTROL
    time = 0.;
#endif
    float t = time - touch;
    if (t < 0. || t > 6.)
        return n;
    float2 v = q - strike * .001;
    float r = length(v);
    float front = .073 * t;
    float a = (r - front) / (.0024 + .003 * t);
    float slope = .39 * cos(3.7 * a) * exp(-.38 * a * a - .78 * t) * (1. - smoothstep(4., 6., t));
    return normalize(n + float3(v.x, 0, v.y) * (slope / max(.0001, r)));
}
float3 waterGlint(float3 reflected, float2 q, float time) {
#ifdef CONTROL
    time = 0.;
#endif
    float t = time - touch;
    if (t < 0. || t > 6.)
        return 0.;
    float a = (length(q - strike * .001) - .073 * t) / (.0024 + .003 * t);
    return exp(-.38 * a * a - .87 * t) * (1. - smoothstep(4., 6., t)) *
           (float3(.94, .85, .62) * pow(saturate(dot(reflected, sun)), 32.) +
            float3(.095, .14, .16) * pow(.5 + .5 * cos(a * 3.7), 4.));
}
