// Diagnostic kernel. Use a quarter step along the same ray, retaining the
// production footprint. Check for gross first-hit errors before and after trees.
#undef picture
float referenceDepth(float3 eye, float3 ray, float limit, float cone) {
    Valley v;
    float lo = 0., t = .001;
    for (int i = 0; i < 12000; ++i) {
        float3 p = eye + t * ray;
        float width = max(.0005, t * cone);
        float gap = p.y - v(p.xz, width);
        if (gap <= 0.) {
            for (int j = 0; j < 10; ++j) {
                float m = .5 * (lo + t);
                float3 q = eye + m * ray;
                if (q.y > v(q.xz, max(.0005, m * cone)))
                    lo = m;
                else
                    t = m;
            }
            return t;
        }
        if (t >= limit)
            return limit;
        lo = t;
        t = min(limit, t + .25 * max(width, v.stepSize(gap, p, t)));
    }
    return -1.;
}

kernel void picture(device float4* out [[buffer(0)]], constant Params& p [[buffer(1)]],
                    uint2 pixel [[thread_position_in_grid]]) {
    if (pixel.x >= 240 || pixel.y >= 100)
        return;
    float2 uv = (4. * float2(pixel) + 2. - float2(480, 201)) / 960.;
    float3 f = p.forward.xyz, x = normalize(float3(f.z, 0, -f.x));
    float3 d = normalize(p.water.w * f + uv.x * x - uv.y * cross(f, x));
    float3 eye = p.eye.xyz - p.water.xyz;
    float water = d.y < 0. ? -eye.y / d.y : faraway;
    float limit = min(9000., water);
    float a = traceHeight(Valley{}, eye, d, limit, 1. / 1008., 680);
    float b = referenceDepth(eye, d, limit, 1. / 1008.);
    float groundError = b < 0. ? -1. : abs(a - b) / b;
    forest(eye, d, a, eye);
    forest(eye, d, b, eye);
    float2 elevations = 2.;
    if (a == water && water < 120.96) {
        float2 q = (eye + d * water).xz;
        float time = p.source.w;
        float3 n = waveNormal(q + float2(0, .23 * time), q, time, water / 1008.);
#ifdef REFLECTION_PROBE
        float3 r = mirrorRay(d, n), o = float3(q.x, .003, q.y);
        out[pixel.x + 240 * pixel.y] = float4(referenceDepth(o, r, 120., .006),
            traceHeight(Valley{}, o, r, 120., .006, 120),
            traceHeight(Valley{}, o, r, 120., .006, 600), 1.);
        return;
#endif
        elevations = float2(reflect(d, n).y, mirrorRay(d, n).y);
    }
#ifdef REFLECTION_PROBE
    out[pixel.x + 240 * pixel.y] = 0.;
#else
    out[pixel.x + 240 * pixel.y] = float4(groundError, abs(a - b) / b, elevations);
#endif
}
