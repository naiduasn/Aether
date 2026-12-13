// A minimal scene. Only the view coordinates and sample time are needed.
struct SceneData {
    uint unused;
};

float3 shade(float2 uv, float t, constant SceneData& data) {
    float3 bg = float3(.003, .008, .026) + .032 * fb(uv * 5. + 15.);
    float2 p = uv / .19;
    float r = length(p);
    float3 light = normalize(float3(cos(.7 * t), .32, sin(.7 * t)));
    float3 rim = float3(.09, .44, .96);
    if (r > 1.)
        return bg + rim * exp(-24. * (r - 1.)) * .3;
    float3 n = float3(p, sqrt(max(0., 1. - r * r)));
    float2 q = float2(atan2(n.x, n.z) + t * .18, n.y * 6.);
    q.y += .44 * fb(3. * q);
    float3 bands = mix(float3(.074, .121, .28), float3(1., .55, .21), fb(q * 5.));
    return bands * (.034 + max(0., dot(n, light))) + rim * pow(1. - n.z, 3.);
}
