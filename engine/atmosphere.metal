// Planet-centred metres. Radiance units are relative to top-of-atmosphere sunlight.
constant float planet = 6371000.;
constant float3 beta = float3(5.8, 13.5, 33.1) * 1e-6;
constant float haze = 21e-6;
constant float3 solar = float3(6.2, 6.05, 5.85);

float2 density(float height) { return exp(-max(height, 0.) / float2(8000, 1200)); }

// Approximate the slant column with curvature at grazing incidence.
float3 beam(float height, float cosine) {
    float2 H = float2(8000, 1200);
    // Quadratic height along the light ray gives a scaled complementary
    // error function. Evaluate its positive branch without exp(x*x).
    float2 k = sqrt(2. * H * max(.0001, 1. - cosine * cosine) / planet);
    float2 x = abs(cosine) / k;
    float2 t = 1. / (1. + .3275911 * x);
    float2 scaled =
        t *
        (.254829592 + t * (-.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))));
    scaled = select(scaled, .56418958 / max(x, .001) * (1. - .5 / max(x * x, .001)), x > 4.);
    if (cosine < 0.)
        scaled = 2. * exp(min(25., x * x)) - scaled;
    float2 column = density(height) * H * 1.77245385 * scaled / k;
    float shadow = smoothstep(-.012, .012, cosine + sqrt(2. * max(height, 0.) / planet));
    return solar * shadow * exp(-beta * column.x - haze * column.y);
}

struct Air {
    float3 light, transmission;
};
Air integrateAir(float3 origin, float3 ray, float lengthM, float3 axis) {
    float mu = dot(ray, axis);
    float pr = 3. * (1. + mu * mu) / (16. * M_PI_F);
    float g = .76;
    float pm = (1. - g * g) / (4. * M_PI_F * pow(1. + g * g - 2. * g * mu, 1.5));
    Air air = {float3(0), float3(1)};
    // Cluster samples near the lower endpoint, where aerosol varies fastest.
    bool descending = dot(origin, ray) < -.5 * lengthM;
    float prev = 0.;
    for (int i = 1; i <= 32; ++i) {
        float u = float(i) / 32.;
        float next = lengthM * (descending ? u * (2. - u) : u * u);
        float3 p = origin + ray * (.5 * (prev + next));
        float h = length(p) - planet;
        float2 mass = density(h) * (next - prev);
        float3 r = beta * mass.x, m = float3(haze * mass.y);
        float3 halfT = exp(-.5 * (r + m));
        air.light +=
            air.transmission * halfT * (r * pr + m * pm) * beam(h, dot(normalize(p), axis));
        air.transmission *= halfT * halfT;
        prev = next;
    }
    return air;
}

float3 clearSky(float3 ray, float3 axis) {
    float b = planet * ray.y;
    float end = sqrt(b * b + 90000. * (2. * planet + 90000.)) - b;
    return integrateAir(float3(0, planet, 0), ray, end, axis).light;
}
