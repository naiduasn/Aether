struct Bird {
    float x, y, z, scale, bank, yaw, pitch, tint;
};
static float ease(float v) {
    v = fminf(1, fmaxf(0, v));
    return v * v * (3.f - 2.f * v);
}
static void buildFleet(Bird* birds, float t) {
    unsigned seed = 23125153;
    auto random = [&]() -> float {
        seed = seed * 1664525u + 1013904223u;
        return (seed >> 8) / 16777216.f;
    };
    for (int i = 0; i < 112; i++) {
        float sign = (i % 2 == 0 ? -1.f : 1.f);
        float start = 23.55f + i * .070f + random() * 1.48f;
        float dt = t - start;
        float speed = 5.f + random() * 9.f;
        float phase = random() * 6.28f;
        float rise = random();
        float z = -5.f + speed * dt;
        float span = 3.75f + random() * 8.2f;
        float slope = .075f + random() * .475f;
        float x =
            sign * (span + slope * fmaxf(z, 0.f)) + 2.6f * sinf(.58f * t + phase) * ease(dt / 3);
        float y = (rise - .62f) * 7.f - 1.6f + (.016f + .232f * rise) * z +
                  1.48f * sinf(.92f * dt + phase);
        float bank = .4f * sinf(1.4f * dt + phase) + .18f * sign;
        float scale = .73f + .48f * random();
        float yaw = .31f * slope * sign;
        float pitch = .041f + .18f * rise;
        if (i < 4) {
            float dt = t - (23.25f + .66f * i);
            float move = ease(dt / 5.f);
            z = -9.f + (i < 2 ? 15.f : 23.f) * move;
            x = sign * ((i < 2 ? 4.22f : 9.4f) + .81f * cosf(dt * 1.04f)) + sinf(.78f * t) * .64f;
            y = (i < 2 ? -1.5f : 1.6f) + 1.13f * sinf(dt * 1.08f + phase);
            scale = 1.02f;
            pitch = .075f;
            yaw = .045f * sign;
            bank = .32f * sinf(dt * 1.27f + phase);
            if (dt < 0)
                z += dt * 7.f;
        }
        birds[i] = {x, y, z, scale, bank, yaw, pitch, random()};
    }
}
