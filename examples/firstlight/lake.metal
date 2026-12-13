// First Light. A moving reflection breaks up the sun and the distant shore.
float3 shade(Sample s, texture2d<float> ridge, device const float* trees, uint count) {
    constexpr sampler linearRepeat(address::repeat, filter::linear);
    float2 p = float2(s.uv.x + s.camera + .035*(s.seconds-21), .145-s.uv.y);
    float depth = max(0.f,-p.y);
    if (depth > 0) {
        float ripple = sin(680*depth + 5*s.seconds + 4*sin(13*p.x + depth*114));
        p.y = depth + (.006 + .10*depth)*ripple;
        p.x += (.02 + .39*depth)*(sin(331*depth+3*s.seconds+11*p.x)+random01(s,3)-.5);
    }
    float dawn = s.ramp;
    float2 sun = float2(.255, mix(-.095f,.325f,dawn));
    float r = distance(p,sun);
    float3 zenith = mix(float3(.015,.022,.087),float3(.12,.39,.72),dawn);
    float3 glow = mix(float3(.24,.068,.114),float3(2.1,.56,.14),dawn);
    float3 c = mix(glow,zenith,smoothstep(0.f,.62f,p.y));
    c += float3(2,.63,.17)*exp(-7*r)*dawn;
    if (r < .084) c += float3(10,6,2);
    for (int i=0; i<3; ++i) {
        float u = .5 + p.x*.39 + i*.27 + .025*sin(p.x*5+i);
        float h = ridge.sample(linearRepeat,float2(u,.5)).r;
        h += .011*sin(85*p.x+i) + .006*sin(181*p.x);
        if (p.y < (.41-.11*i)*h - .038*i)
            c = mix(float3(.019,.029,.088),glow*.25,dawn*exp(-4*r)) * (1.-.34*i);
    }
    if (depth > 0) c = c*float3(.42,.54,.7)+float3(.005,.013,.03);
    float bank = .36*powr(abs(s.uv.x),4.f)-.31;
    float y = .145-s.uv.y;
    if (y < bank) return float3(.002,.004,.012);
    for (uint j=0; j<count; ++j) {
        float x = trees[j] - s.camera;
        float h = .17 + .24*fract(17.3*abs(x));
        float t = (y - (.36*powr(abs(x),4.f)-.31))/h;
        float width = h*(1-t)*(.095+.082*fract(10*t)+.009*sin(720*s.uv.x));
        if (t>0 && t<1 && abs(s.uv.x-x)<max(.004f*(1-t),width)) return float3(.002,.004,.012);
    }
    return c;
}
