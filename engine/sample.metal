// Called once per shutter sample. Accumulate linear light before bloom and tone mapping.
kernel void scene(constant Config& c [[buffer(0)]], constant SceneData& data [[buffer(1)]],
                  texture2d<half, access::read_write> target [[texture(0)]],
                  uint2 gid [[thread_position_in_grid]]) {
    float2 pix = float2(gid) + .5;
    if (c.samples > 1)
        pix += fract((float(c.sampleID) + hash(float2(gid))) * float2(.75487766, .56984029)) - .5;
    float2 uv = (pix - .5 * float2(c.w, c.h)) / float(c.w);
    uv.y *= -1.;
    float3 col = clamp(shade(uv, c.time, data), 0., 32.);
    if (c.sampleID > 0)
        col += float3(target.read(gid).rgb);
    if (c.sampleID == c.samples - 1)
        col /= float(c.samples);
    target.write(half4(half3(col), 1.h), gid);
}
