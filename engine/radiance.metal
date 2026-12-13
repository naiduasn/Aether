// All directions are unit vectors. View and light point away from a surface.
struct Lens { float3 eye, forward, right; float aperture, focus, scale; };
struct Ray { float3 o, d; };

float2 unitDisk(float2 u) {
    float a = 2*M_PI_F*u.x;
    return sqrt(u.y)*float2(cos(a),sin(a));
}

Ray thinLens(Lens c, float2 uv, float2 u) {
    float3 up = cross(c.right,c.forward);
    float2 l = c.aperture*unitDisk(u);
    float3 offset = c.right*l.x + up*l.y;
    float3 pin = c.forward + c.scale*(c.right*uv.x - up*uv.y);
    return {c.eye+offset, normalize(pin*c.focus-offset)};
}

float3 orient(float3 n, float2 xy, float z) {
    float3 x = normalize(cross(abs(n.y)<.99f ? float3(0,1,0) : float3(0,0,1),n));
    return xy.x*x + xy.y*cross(n,x) + z*n;
}

float3 cosineDirection(float3 n, float2 u) {
    return orient(n,unitDisk(u),sqrt(1-u.y));
}

struct Sun { float3 axis, radiance; float cosRadius; };

float solidAngle(Sun sun) { return 2*M_PI_F*(1-sun.cosRadius); }

float3 sampleSun(Sun sun, float2 u) {
    float mu = mix(sun.cosRadius,1.f,u.y);
    return orient(sun.axis,unitDisk(float2(u.x,1-mu*mu)),mu);
}

float3 solarDisk(Sun sun, float3 d) {
    return dot(d,sun.axis) >= sun.cosRadius ? sun.radiance : float3(0);
}

// Single scattering in a homogeneous slab with vertical optical depths.
// Uniform incident irradiance along the column, no ground or multiple scatter.
float3 skyRadiance(Sun sun, float3 d, float3 rayleigh, float aerosol, float g) {
    float mu = clamp(dot(d,sun.axis),-1.f,1.f);
    float pr = 3*(1+mu*mu)/(16*M_PI_F);
    float pm = (1-g*g)/(4*M_PI_F*powr(1+g*g-2*g*mu,1.5f));
    float3 tau = rayleigh+aerosol;
    return sun.radiance*solidAngle(sun)*(pr*rayleigh+pm*aerosol)/tau
           *(1-exp(-tau/max(.025f,d.y)));
}

// Lambert plus isotropic GGX with separable Smith masking, Schlick Fresnel.
// Return BRDF * cosine / sampling density. Set f0=0 for pure Lambert.
float3 roughSurface(float3 a, float3 n, float3 v, float3 l, float rough, float f0, float pdf) {
    float nl = dot(n,l), nv = dot(n,v);
    if (nl <= 0 || nv <= 0) return 0;
    float3 h = normalize(v+l);
    float nh = saturate(dot(n,h));
    float a2 = powr(max(.05f,rough),4.f);
    float q = nh*nh*(a2-1)+1;
    float2 c = float2(nl,nv);
    float2 mask = c+sqrt(a2+(1-a2)*c*c);
    float f = f0 > 0 ? mix(f0,1.f,powr(1-saturate(dot(v,h)),5.f)) : 0;
    return (a*(1-f) + f*a2/(q*q*mask.x*mask.y))*nl/(M_PI_F*pdf);
}

struct Split { float3 reflected, transmitted; float reflectance; };

// n faces the incident medium. eta = incident IOR / transmitted IOR.
// Split returns power fractions. For radiance traced from the camera, scale
// unpaired transmission by eta squared. Paired entry/exit factors cancel.
Split dielectric(float3 d, float3 n, float eta) {
    float3 t = refract(d,n,eta);
    float ci = saturate(-dot(n,d)), ct = -dot(n,t);
    float3 r = reflect(d,n);
    if (ct <= 0) return {r,0,1};
    float s = (eta*ci-ct)/(eta*ci+ct);
    float p = (ci-eta*ct)/(ci+eta*ct);
    return {r,t,.5f*(s*s+p*p)};
}
