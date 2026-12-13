// Local leaf coordinates, +Y up. Lighting map from bake.py.
constant float3 center(0,.45,0);
constant float waterIOR = 1.33f;
#ifdef ATMOSPHERE
#define sun daylightSun()
#else
constant Sun sun = {float3(-.65,.62,-.44)/1.00024997, float3(800,674,498), .99885};
#endif
uint hash32(uint x) {
    x ^= x >> 16;
    x *= 0x7feb352du;
    x ^= x >> 15;
    x *= 0x846ca68bu;
    return x ^ (x >> 16);
}

float random01(uint key, uint dimension) {
    return float(hash32(key + dimension * 0x9e3779b9u) >> 8) * 0x1p-24f;
}

float noise2(float2 p) {
    uint2 cell = as_type<uint2>(int2(floor(p)));
    uint k = cell.x + 701u*cell.y;
    float2 a = smoothstep(0.f, 1.f, fract(p));
    return mix(mix(random01(k,0), random01(k+1,0), a.x),
               mix(random01(k+701,0), random01(k+702,0), a.x), a.y);
}

float3 blade(float2 p) {
    float v = p.y - .38 + .15*sin(p.x*.64);
    float u = p.x - .63*abs(v) - .12*v*v + .016*sin(8*v + p.x) + .07*noise2(p*2) + .008*noise2(p*17);
    float rib = exp(-32*abs(v));
    float veins = exp(-38*abs(sin(4.4*u + .56*sin(3*u) + .25*sin(6*u))));
    float cells = noise2(p*97) + noise2(p*37) + noise2(p*12) - 1.5;
    float tissue = .13 + .42*noise2(p*1.5) + .09*sin(9*u) + .16*cells;
    float3 green = mix(float3(.004, .04, .017), float3(.086, .214, .021), tissue);
    return mix(max(green,float3(.002)), float3(.34, .42, .08), saturate(.92*rib + .43*veins));
}

// Broad cool fill stands in for multiple scattering and reflected skylight.
float3 daylight(float3 d) {
#ifdef ATMOSPHERE
    return clearSky(normalize(float3(d.x,max(0.f,d.y),d.z)),sun.axis);
#else
    return skyRadiance(sun,d,float3(.14,.32,.78),.095,.74)
           + mix(float3(.59,.47,.36),float3(.13,.32,.55),saturate(d.y));
#endif
}

float3 environment(float3 d) {
    float3 sky = daylight(d);
    float2 uv = float2(d.x+.32*d.z,d.y);
    float grove = .6*noise2(uv*9)+.26*noise2(uv*27)+.14*noise2(uv*73);
    float edge = smoothstep(-.03f,.08f,d.y+.05f+.68f*(grove-.5f));
    float3 trees = mix(float3(.003,.014,.021),float3(.033,.14,.086),grove*grove);
    trees += float3(1.8,1.4,.75)*smoothstep(.68f,.8f,grove);
    return mix(trees,sky,edge)+solarDisk(sun,d);
}

float flux(float2 p, device const float* data) {
    float2 uv = (p+1.25)*64;
    if (any(uv<0) || any(uv>=255)) return 0;
    uint i = uint(uv.x)+256*uint(uv.y);
    float2 t = fract(uv);
    return mix(mix(data[i],data[i+1],t.x),mix(data[i+256],data[i+257],t.x),t.y);
}

struct Lighting { float3 skyDir, sky, direct; device const float* map; };

Surface leaf(float2 p, float3 view, Lighting light) {
    float3 a = blade(p);
    float3 n(0,1,0);
    float3 delta = center-float3(p.x,0,p.y);
    float3 direct = light.direct;
    float pdf = 1/solidAngle(sun);
#if COSINE_SUN
    direct = light.skyDir;
    pdf = direct.y/M_PI_F;
#elif POINT_SUN
    direct = sun.axis;
#endif
    float3 offset = delta-direct*max(0.f,dot(delta,direct));
    float3 rgb = roughSurface(a,n,view,light.skyDir,.56,.025,light.skyDir.y/M_PI_F)*light.sky;
    rgb *= mix(.37f,1.f,smoothstep(.82f,1.25f,length(p)));
    if (dot(offset,offset)>1)
        rgb += roughSurface(a,n,view,direct,.56,.025,pdf)*solarDisk(sun,direct);
    rgb += a*sun.radiance*(solidAngle(sun)/M_PI_F)*flux(p,light.map);
    return {rgb,a,n};
}

Surface outside(float3 o, float3 d, Lighting light) {
    if (d.y < 0) {
        float2 p = o.xz-d.xz*(o.y/d.y);
        float2 q = (p-float2(0,.38))/float2(8,2.55);
        if (dot(q,q)<1) return leaf(p,-d,light);
    }
    return {environment(d),0,0};
}

Surface traceDrop(Ray ray, Lighting light, uint bounces) {
    float3 o = ray.o, d = ray.d;
    float3 oc = o-center;
    float b = dot(oc,d), det = b*b-dot(oc,oc)+1;
    float t = -b-sqrt(max(0.f,det));
    if (det<=0 || t<=0 || o.y+t*d.y<=0) return outside(o,d,light);

    o += t*d;
    float3 n = normalize(o-center);
    Split path = dielectric(d,n,1/waterIOR);
    Surface result = {path.reflectance*outside(o,path.reflected,light).rgb,float3(1),n};
    float3 weight = float3(1-path.reflectance);
    d = path.transmitted;
    for (uint bounce=1; bounce<bounces; ++bounce) {
        float chord = -2*dot(o-center,d);
        float distance = d.y<0 ? min(chord,-o.y/d.y) : chord;
        weight *= exp(-float3(.15,.054,.024)*distance);
        o += distance*d;
        if (distance<chord) {
            // This camera path ends underwater. There is no second
            // interface to cancel the entry radiance scale.
            result.rgb += weight*leaf(o.xz,-d,light).rgb/(waterIOR*waterIOR);
            break;
        }
        path = dielectric(d,normalize(center-o),waterIOR);
        if (path.reflectance<1)
            result.rgb += weight*(1-path.reflectance)*outside(o,path.transmitted,light).rgb;
        weight *= path.reflectance;
        d = path.reflected;
    }
    return result;
}

Surface transport(Sample s, device const float* data, uint count) {
    if (count != 65536) return {float3(NAN),0,0};
    float3 forward = normalize(float3(0,-.39,-1));
#ifdef ATMOSPHERE
    // Fixed physical camera. Only the tracer and baked leaf are in bead units.
    Lens lens = {(float3(.000486,.0007965,0)-.0108*forward)/beadMetres,
                 forward,normalize(float3(.98,-.2,.078)),.00017145/beadMetres,
                 (mix(.008721f,.01107f,s.ramp)+s.camera*.00135)/beadMetres,.86*804/1920};

#else
    Lens lens = {float3(.36,.59,0)-8*forward,forward,normalize(float3(.98,-.2,.078)),
                 .127,mix(6.46f,8.2f,s.ramp)+s.camera,.86*804/1920};
#endif
    Ray ray = thinLens(lens,s.uv,float2(random01(s,4),random01(s,5)));
    float3 l = cosineDirection(float3(0,1,0),float2(random01(s,6),random01(s,7)));
    Lighting light = {l,daylight(l),
                      sampleSun(sun,float2(random01(s,8),random01(s,9))),data};
    return traceDrop(ray,light,s.bounces);
}
