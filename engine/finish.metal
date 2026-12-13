constexpr sampler lin(coord::normalized, address::clamp_to_edge, filter::linear);
kernel void down(constant Config& c [[buffer(0)]],
                 texture2d<half, access::sample> src [[texture(0)]],
                 texture2d<half, access::write> dst [[texture(1)]],
                 uint2 gid [[thread_position_in_grid]]) {
    float2 dim = float2(dst.get_width(), dst.get_height()), uv = (float2(gid) + .5) / dim;
    float2 p = .465 / dim;
    half3 sum = src.sample(lin, uv).rgb * half(.4);
    sum += half(.15) * (src.sample(lin, uv + p).rgb + src.sample(lin, uv - p).rgb +
                        src.sample(lin, uv + float2(p.x, -p.y)).rgb +
                        src.sample(lin, uv + float2(-p.x, p.y)).rgb);
    dst.write(half4(sum, 1), gid);
}
float3 grade(float3 x) {
    x = max(x, 0.);
    x = (x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14);
    return pow(saturate(x), float3(.4545));
}
kernel void finish(constant Config& c [[buffer(0)]], device uchar4* out [[buffer(1)]],
                   texture2d<half> src [[texture(0)]], texture2d<half> a [[texture(1)]],
                   texture2d<half> b [[texture(2)]], texture2d<half> d [[texture(3)]],
                   texture2d<half> e [[texture(4)]], texture2d<half> f [[texture(5)]],
                   texture2d<half> g [[texture(6)]], uint2 gid [[thread_position_in_grid]]) {
    float2 dim = float2(c.w, c.h), uv = (float2(gid) + .5) / dim, q = uv - .5;
    float2 shift = q * dot(q, q) * .0033;
    float3 col =
        float3(src.sample(lin, uv + shift).r, src.sample(lin, uv).g, src.sample(lin, uv - shift).b);
    float3 bloom = float3(.045h * a.sample(lin, uv).rgb + .06h * b.sample(lin, uv).rgb +
                          .08h * d.sample(lin, uv).rgb + .11h * e.sample(lin, uv).rgb +
                          .125h * f.sample(lin, uv).rgb + .14h * g.sample(lin, uv).rgb);
    half3 streak = 0;
    for (int i = -12; i <= 12; i++) {
        half3 v = b.sample(lin, uv + float2(.0065 * i, 0)).rgb;
        streak += max(v - 1.h, 0.h) * half(.008 * (1. - abs(float(i)) / 13.));
    }
    col = col * .86 + bloom + float3(streak) * float3(.59, .78, 1.);
    col *= 1. - .98 * dot(q, q);
    col = grade(col * .81);
    col = mix(float3(dot(col, float3(.2126, .7152, .0722))), col, 1.098);
    col = col * (.865 + .173 * col);
    float grain = hash(float2(gid) + float2(c.frame * 13 % 512, c.frame * 79 % 512)) - .5;
    col = col * float3(.99, .992, 1.) + float3(.004, .006, .011) + grain * .021;
    out[gid.y * c.w + gid.x] = uchar4(uchar3(saturate(col) * 255. + .5), 255);
}
