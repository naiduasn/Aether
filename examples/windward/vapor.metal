// Sunlight through the billows below the fleet
float mistDensity(float3 p) {
    float2 q = p.xz * float2(.021, .018);
    float edge = fb(q, 5);
    float height = 9. + 26. * edge + 6.2 * noise(q * 2.15) - .068 * abs(p.x);
    float dev = p.y - height;
    if (dev > 7.)
        return 0.;
    float f = fb(q * 3.1 + p.y * float2(.066, .047), 4);
    return ss(3., -5., dev + 8. * (f - .5)) * ss(7., 19., p.y);
}
float3 vapor(float3 o, float3 d, float3 col, float t, float depth) {
    float fade = ss(22.8, 28., t) * ss(.31, .136, d.y);
    if (fade <= 0.)
        return col;
    float3 sd = filmSun(t);
    float silver = pow(sat(dot(d, sd)), 16.);
    float trans = 1.;
    float3 light = 0.;
    float u = 10. + hash(floor(d.xy * 1324.)) * .78;
    for (int i = 0; i < 37; i++) {
        if (u > depth || trans < .018)
            break;
        float3 p = o + u * d;
        if (p.y < 6. && d.y < 0.)
            break;
        if (p.y > 45. && d.y >= 0.)
            break;
        float stepSize = 1.41 + u * .09;
        if (p.y < 45.) {
            float dens = mistDensity(p) * ss(17., 60., u);
            if (dens > .001) {
                float dl = mistDensity(p + sd * 6. + float3(0, 1.6, 0));
                float direct = sat(.41 + 1.5 * (dens - dl) + .036 * (p.y - 26.));
                float3 shade = mix(float3(.059, .046, .104), float3(.59, .235, .088), direct);
                shade += gold() * silver * (.052 + .35 * direct);
                shade += float3(.94, .56, .23) * pow(1. - dens, 3.) * direct;
                float absorb = 1. - exp(-stepSize * .245 * dens);
                light += trans * absorb * mix(shade, float3(.27, .098, .074), ss(115., 380., u));
                trans *= 1. - absorb;
            }
        }
        u += stepSize;
    }
    return mix(col, light + col * trans, fade);
}
