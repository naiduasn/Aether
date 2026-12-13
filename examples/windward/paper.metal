// The glider is a folded sheet. All the creases share vertices so that
// it stays watertight as the outer folds give a little in the wind.
struct pgHit {
    float t;
    float3 n;
    int panel;
    float side;
};
inline void pgFace(float3 o, float3 d, float3 a, float3 b, float3 c, int panel, float side,
                   thread pgHit& h) {
    float3 e = b - a, f = c - a, q = o - a, s = cross(d, f), r = cross(q, e);
    float det = dot(e, s);
    if (abs(det) < 1.e-8f)
        return;
    float3 uvt = float3(dot(q, s), dot(d, r), dot(f, r)) / det;
    if (min(uvt.x, uvt.y) < -0.000003f || uvt.x + uvt.y > 1.000003f || uvt.z >= h.t ||
        uvt.z <= 0.0001f)
        return;
    h.t = uvt.z;
    h.n = normalize(cross(e, f)) * sign(det);
    h.panel = panel;
    h.side = side;
}
inline float pgHash(float2 p) {
    float3 a = fract(float3(p.xyx) * float3(0.1031f, 0.1030f, 0.0973f));
    a += dot(a, a.yzx + 33.33f);
    return fract((a.x + a.y) * a.z);
}
inline float pgNoise(float2 p) {
    float2 q = floor(p), b = fract(p);
    b = b * b * (3.f - 2.f * b);
    return mix(mix(pgHash(q), pgHash(q + float2(1, 0)), b.x),
               mix(pgHash(q + float2(0, 1)), pgHash(q + 1.f), b.x), b.y) -
           .5f;
}
inline float pgLine(float x, float width, float aa) {
    return (1.f - smoothstep(width - aa, width + aa, abs(x))) * min(1.f, width / max(aa, .0001f));
}
inline float pgStar(float2 p, float aa) {
    // Eight point mariner's compass, with unequal arms and a punched centre.
    float r = length(p);
    float2 a = abs(p);
    float2 b = abs(float2(p.x + p.y, p.x - p.y) * .70710678f);
    float card = min(a.x + .151f * a.y - .027f, a.y + .21f * a.x - .027f);
    float diag = min(b.x, b.y) + .245f * max(b.x, b.y) - .0215f;
    float stamp =
        (1.f - smoothstep(-aa, aa, min(card, diag))) * smoothstep(.012f - aa, .012f + aa, r);
    float ring = pgLine(r - .104f, .003f, aa) * smoothstep(.009f, .015f, min(a.x, a.y));
    return max(stamp, max(ring, pgLine(r, .006f, aa)));
}
inline float4 paper(float3 o, float3 d, float3 sunDir, float daylight, float time) {
    const float4 miss = float4(0, 0, 0, 1.e6f);
    float nearT = max(0.f, -dot(o, d));
    float3 delta = o + nearT * d;
    if (dot(delta, delta) > 3.16f)
        return miss;

    pgHit h = {1.e6f, float3(0, 1, 0), -1, 0.f};
    float3 nose = float3(0, .024f, 1.40f);
    float3 keel = float3(0, -.426f, -.972f);
    float sail =
        .023f * sin(5.1f * time) + .012f * sin(9.43f * time + .61f) + .008f * sin(14.77f * time);
    for (int i = 0; i < 2; i++) {
        float side = i == 0 ? 1.f : -1.f;
        float bend = sail + side * .013f * sin(6.81f * time + 1.21f);
        float3 root = float3(.133f * side, .012f, -.776f);
        float3 inner = float3(.049f * side, -.321f, -.903f);
        float3 lip = float3(.190f * side, .003f, -.789f);
        float3 back = float3(.833f * side, .091f + bend * .46f, -.946f);
        float3 crease = float3(1.167f * side, .164f + bend, -1.027f);
        float3 tip =
            float3(1.300f * side, .264f + bend * 1.3f + .008f * sin(time * 13.f + side), -1.059f);
        // The return fold under the leading edge is visible from behind.
        float3 under = float3(.752f * side, .048f + bend * .41f, -.91f);
        pgFace(o, d, nose, keel, inner, 0, side, h);
        pgFace(o, d, nose, inner, root, 1, side, h);
        pgFace(o, d, nose, root, lip, 2, side, h);
        pgFace(o, d, nose, lip, back, 3, side, h);
        pgFace(o, d, nose, back, crease, 4, side, h);
        pgFace(o, d, nose, crease, tip, 5, side, h);
        pgFace(o, d, nose, under, crease, 6, side, h);
    }
    if (h.panel < 0)
        return miss;
    float3 pos = o + h.t * d;
    float3 n = h.n;
    float2 p = float2(abs(pos.x), pos.z);
    float aft = clamp((1.4f - p.y) / 2.46f, .0f, 1.f);
    float span = p.x / max(.001f, aft);
    float aa = clamp(.00052f * h.t, .0005f, .032f);
    float2 uv = p + float2(.37f * pos.y, .14f * pos.y);
    float grain = pgNoise(uv * 130.f) * .082f + pgNoise(uv * 46.f) * .048f +
                  pgNoise(uv * float2(199, 41)) * .045f + pgNoise(uv * 8.f) * .05f;
    float2 warp = float2(pgNoise(uv * 4.8f), pgNoise(uv * 6.5f + 32.f));
    n = normalize(n + float3(warp.x + grain, 0, warp.y + grain) * .049f);
    float3 sun = normalize(sunDir + float3(.0001f, 0, 0));
    float3 moon = normalize(float3(-.51f, .63f, .48f));
    float falloff = 1.f - .23f * aft + .12f * span;
    float rim = pow(max(0.f, 1.f - abs(dot(n, d))), 3.f);
    float facing = saturate(dot(n, moon));
    float3 night = float3(.128f, .216f, .334f) + float3(.36f, .50f, .61f) * facing;
    night += float3(.16f, .26f, .38f) * rim;
    float3 gold = float3(1.f, .53f, .21f);
    float warm = saturate(dot(n, sun));
    float scatter = pow(saturate(dot(d, sun)), 5.f);
    float3 day = float3(.87f, .662f, .46f) + float3(1.12f, .78f, .43f) * warm +
                 float3(.63f, .32f, .104f) * (rim + .47f * scatter + .42f * (1.f - aft));
    float3 color = mix(night, day, daylight);
    if (n.y < 0.f || h.panel == 6) {
        color *= .33f;
        color += gold * (.13f + .45f * daylight) * (.6f + .4f * span);
    }
    if (h.panel < 2) {
        // The deep V only gets sky light near the shoulders.
        float openness = saturate((pos.y + .42f) / .43f);
        color *= .13f + .55f * openness * openness;
        color += gold * (.082f + .19f * daylight) * (1.f - openness);
        if (h.panel == 0)
            color *= .56f;
    } else {
        float shadow = exp(-max(0.f, p.x - .0611f * (1.4f - p.y)) * 19.f);
        color *= 1.f - .48f * shadow;
        if (h.panel == 2)
            color *= 1.38f;
        if (h.panel == 4)
            color *= .86f;
        if (h.panel == 5)
            color *= 1.1f;
        float fold = abs(p.x - .48084f * (1.4f - p.y));
        color *= 1.f - .23f * exp(-fold * 100.f);
        color += mix(float3(.31f, .49f, .68f), gold, daylight) * exp(-fold * 315.f);
    }
    color *= falloff * (1.f + grain);
    float tail = (p.y + .744f + .242f * p.x) * .971f;
    float edge = ((1.4f - p.y) * .52867f - p.x) * .884f;
    if (h.panel >= 2 && h.panel <= 5) {
        float foil = max(pgLine(edge - .039f, .009f, aa), pgLine(edge - .064f, .0023f, aa));
        foil = max(foil, pgLine(tail - .028f, .004f, aa) * smoothstep(.055f, .074f, edge));
        if (h.side > 0.f)
            foil = max(foil, pgStar(p - float2(.572f, -.451f), aa));
        float3 l = normalize(mix(moon, sun, daylight) - d + float3(0, .00001f, 0));
        float glint = pow(saturate(dot(l, n)), 23.f);
        float shine =
            pow(saturate(1.f - abs(.75f * p.x + .36f * p.y + .62f * sin(time * 1.27f))), 9.f);
        float3 ink = float3(.45f, .156f, .036f) * (.67f + daylight) +
                     float3(1.f, .59f, .206f) * (.21f + 3.2f * glint + 2.55f * shine);
        color = mix(color, ink * (1.f + grain * 2.f), foil);
        float luminous = max(pgLine(tail, .0031f, aa), pgLine(edge, .0045f, aa));
        color += luminous * mix(float3(.78f, 1.23f, 1.42f), float3(3.1f, 1.73f, .79f), daylight);
    }
    return float4(color, h.t);
}
