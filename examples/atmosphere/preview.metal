    float3 c = col * float3(.91, 1., 1.14) * p.forward.w * (.87 - .65 * dot(uv, uv));
    c = c * (2.51 * c + .03) / (c * (2.43 * c + .59) + .14);
    c = pow(saturate(c), float3(1. / 2.2));
    return c;
}

kernel void picture(device uchar4* out [[buffer(0)]], constant Params& p [[buffer(1)]],
                    texture3d<float> tex [[texture(0)]], uint2 pixel [[thread_position_in_grid]]) {
    float2 uv = (float2(pixel) + .5 - float2(480, 201)) / 960.;
    float spread = smoothstep(50000., 450000., p.eye.w) / 960.;
#ifdef WORLD
    spread = max(spread, (1. - smoothstep(39., 42.333333, p.source.w)) / 960.);
#endif
    float3 c = sampleFlight(p, tex, uv + float2(.125, .375) * spread);
    if (spread > 0.) {
        c += sampleFlight(p, tex, uv + float2(-.125, -.375) * spread);
        c += sampleFlight(p, tex, uv + float2(-.375, .125) * spread);
        c += sampleFlight(p, tex, uv + float2(.375, -.125) * spread);
        c *= .25;
    }
    out[pixel.y * 960 + pixel.x] = uchar4(uchar3(255. * c + .5), 255);
}
