// One renderer host for the lowered Last Drop scene. nvcc builds the CUDA
// backend; clang++ -x c++ builds the CPU smoke backend from the same file.
// There is no fallback between them: the CUDA build fails without a device.
//
// stdin:  Request, 64-byte camera pose (production.pose), 128^3 R8 volume.
// stdout: identity line, then planar B,G,R float32 scanlines (core.metal).
// stderr: one "TIMING {json}" line.
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

#include "scene.h"  // lower.py output for one part: Pass, Params, render(...)

#ifdef __CUDACC__
#include <cuda_runtime.h>
#define BACKEND "cuda"
#else
#include <thread>
#define BACKEND "cpu"
#endif

struct Request {
    uint32_t width, height, frame, seed, spp, batch, numerator, denominator;
};
static_assert(sizeof(Request) == 32 && sizeof(msl::Params) == 64 && sizeof(msl::Pass) == 56,
              "wire layout");
constexpr int SIZE = 128;

static void fail(const std::string& reason) {
    fprintf(stderr, "%s\n", reason.c_str());
    exit(1);
}
static void readBytes(void* dst, size_t size) {
    if (fread(dst, 1, size, stdin) != size)
        fail("Short render request");
}
static double now() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch())
        .count();
}

#ifdef __CUDACC__
#define CHECK(x)                                                                  \
    do {                                                                          \
        cudaError_t e = (x);                                                      \
        if (e != cudaSuccess)                                                     \
            fail(std::string(#x) + ": " + cudaGetErrorString(e));                 \
    } while (0)

__global__ void dispatch(float* out, msl::Pass p, msl::Params data, msl::texture3d<float> tex) {
    unsigned x = blockIdx.x * blockDim.x + threadIdx.x, y = blockIdx.y * blockDim.y + threadIdx.y;
    if (x < p.width && y < p.height)
        msl::render(out, p, data, tex, msl::uint2(x, y));
}

static std::string identity() {
    int count = 0, device = 0, driver = 0, runtime = 0;
    CHECK(cudaGetDeviceCount(&count));
    if (!count)
        fail("CUDA device required");
    CHECK(cudaGetDevice(&device));
    cudaDeviceProp prop;
    CHECK(cudaGetDeviceProperties(&prop, device));
    CHECK(cudaDriverGetVersion(&driver));
    CHECK(cudaRuntimeGetVersion(&runtime));
    char uuid[64], *at = uuid;
    for (int i = 0; i < 16; ++i)
        at += snprintf(at, 3, "%02x", (unsigned char)prop.uuid.bytes[i]);
    // The installed NVIDIA kernel driver build, e.g. 570.124.06. cudaDriverGetVersion
    // only reports the CUDA API level the driver supports (e.g. 12080).
    char nvidia[64] = "";
    if (FILE* f = fopen("/proc/driver/nvidia/version", "r")) {
        char text[512] = "";
        size_t n = fread(text, 1, sizeof text - 1, f);
        fclose(f);
        text[n] = 0;
        // "...Kernel Module  570.124.06  ..." or "...Open Kernel Module for x86_64  570.124.06 ..."
        const char* at = strstr(text, "Kernel Module");
        char word[64];
        int used = 0;
        for (at = at ? at + strlen("Kernel Module") : nullptr;
             at && sscanf(at, " %63s%n", word, &used) == 1; at += used)
            if (word[0] >= '0' && word[0] <= '9' && strchr(word, '.')) {
                strcpy(nvidia, word);
                break;
            }
    }
    if (!nvidia[0])
        fail("NVIDIA driver build unavailable from /proc/driver/nvidia/version");
    char line[1024];
    snprintf(line, sizeof line,
             "cuda device=\"%s\" uuid=%s sm=%d.%d nvidia=%s driver_api=%d runtime=%d nvcc=%d.%d.%d",
             prop.name, uuid, prop.major, prop.minor, nvidia, driver, runtime,
             __CUDACC_VER_MAJOR__, __CUDACC_VER_MINOR__, __CUDACC_VER_BUILD__);
    return line;
}
#else
static unsigned threads() {
    unsigned n = std::thread::hardware_concurrency();
    return n ? n : 1;
}
static std::string identity() {
    char line[1024];
    snprintf(line, sizeof line, "cpu threads=%u compiler=\"%s\"", threads(), __VERSION__);
    return line;
}
#endif

// Self-test vectors for Python: Philox through the lowered Core block() and
// random01(), sampler probes and the mip chain checksum. Same code on CPU and CUDA.
constexpr int PROBES = 14;
struct SelfTest {
    uint32_t philox[3][4];
    float random[4], probe[PROBES][4], sampled[PROBES];
};
MSL_SCENE void selfTest(SelfTest* o, msl::texture3d<float> tex) {
    const msl::uint4 counters[3] = {
        {0u, 0u, 0u, 0u}, {~0u, ~0u, ~0u, ~0u}, {0x243f6a88u, 0x85a308d3u, 0x13198a2eu, 0x03707344u}};
    const msl::uint2 keys[3] = {{0u, 0u}, {~0u, ~0u}, {0xa4093822u, 0x299f31d0u}};
    const float probes[PROBES][4] = {
        {.5f / SIZE, .5f / SIZE, .5f / SIZE, 0}, {.25f, .5f, .75f, 0}, {-1e-3f, .3f, .6f, 0},
        {1 - 1e-3f, .3f, .6f, 0}, {.999f, .001f, .5f, 0}, {2.37f, -5.81f, 11.2f, 0},
        {.37f, .19f, .81f, 2.5f}, {.37f, .19f, .81f, 2}, {.37f, .19f, .81f, 3}, {.4f, .6f, .2f, 7},
        {.4f, .6f, .2f, 100}, {.4f, .6f, .2f, -3}, {.4f, .6f, .2f, NAN},
        {3900.123f, -812.5f, 77.77f, 1.25f}};
    for (int i = 0; i < 3; ++i) {
        msl::uint4 r = msl::block(counters[i], keys[i]);
        for (int k = 0; k < 4; ++k)
            o->philox[i][k] = r[k];
    }
    msl::Sample s = {77777u, 998u, 31u, 15u, 0, 0, 0, 0, 0};
    for (int d = 0; d < 4; ++d)
        o->random[d] = msl::random01(s, uint32_t(d * 5));
    msl::sampler linear(msl::coord::normalized, msl::address::repeat, msl::filter::linear,
                        msl::mip_filter::linear);
    for (int i = 0; i < PROBES; ++i) {
        for (int k = 0; k < 4; ++k)
            o->probe[i][k] = probes[i][k];
        o->sampled[i] =
            tex.sample(linear, msl::float3(probes[i][0], probes[i][1], probes[i][2]),
                       msl::level(probes[i][3]))
                .x;
    }
}
#ifdef __CUDACC__
__global__ void selfTestKernel(SelfTest* o, msl::texture3d<float> tex) { selfTest(o, tex); }
#endif

static void selftest() {
    std::vector<uint8_t> volume(SIZE * SIZE * SIZE * 8 / 7 + 8);
    for (uint32_t i = 0; i < SIZE * SIZE * SIZE; ++i)
        volume[i] = uint8_t((i * 2654435761u) >> 24);
    msl::texture3d<float> tex{};
    tex.size = SIZE;
    size_t bytes = msl::mips(volume.data(), SIZE, tex.offset, &tex.levels);
    uint64_t fnv = 1469598103934665603ull;
    for (size_t i = 0; i < bytes; ++i)
        fnv = (fnv ^ volume[i]) * 1099511628211ull;
    SelfTest h;
#ifdef __CUDACC__
    uint8_t* dvol;
    SelfTest* d;
    CHECK(cudaMalloc(&dvol, bytes));
    CHECK(cudaMalloc(&d, sizeof *d));
    CHECK(cudaMemcpy(dvol, volume.data(), bytes, cudaMemcpyHostToDevice));
    tex.data = dvol;
    selfTestKernel<<<1, 1>>>(d, tex);
    CHECK(cudaGetLastError());
    CHECK(cudaMemcpy(&h, d, sizeof h, cudaMemcpyDeviceToHost));
#else
    tex.data = volume.data();
    selfTest(&h, tex);
#endif
    printf("{\"backend\":\"%s\",\"mips\":\"%016llx\",\"levels\":%d,\"philox\":[", BACKEND,
           (unsigned long long)fnv, tex.levels);
    for (int i = 0; i < 3; ++i)
        printf("%s[%u,%u,%u,%u]", i ? "," : "", h.philox[i][0], h.philox[i][1], h.philox[i][2],
               h.philox[i][3]);
    printf("],\"random\":[");
    for (int d = 0; d < 4; ++d)
        printf("%s%.9g", d ? "," : "", h.random[d]);
    printf("],\"probes\":[");
    for (int i = 0; i < PROBES; ++i) {
        printf("%s[", i ? "," : "");
        for (int k = 0; k < 5; ++k) {
            float v = k < 4 ? h.probe[i][k] : h.sampled[i];
            printf(isnan(v) ? "%sNaN" : "%s%.9g", k ? "," : "", v);
        }
        printf("]");
    }
    printf("]}\n");
}

int main(int argc, char** argv) {
    // init: process start to a ready device. CUDA: context creation in identity()
    // plus forcing the lazily loaded module (CUDA_MODULE_LOADING=LAZY, the 12.x default).
    double i0 = now();
    std::string id = identity();
#ifdef __CUDACC__
    if (argc == 1) {
        cudaFuncAttributes attributes;
        CHECK(cudaFuncGetAttributes(&attributes, dispatch));
    }
#endif
    double init = now() - i0;
    if (argc == 2 && !strcmp(argv[1], "--identity")) {
        printf("%s\n", id.c_str());
        return 0;
    }
    if (argc == 2 && !strcmp(argv[1], "--selftest")) {
        selftest();
        return 0;
    }
    if (argc != 1)
        fail("Unknown mode");
    double t0 = now();
    Request r;
    readBytes(&r, sizeof r);
    auto valid = [](unsigned x, unsigned limit) { return x && x <= limit; };
    if (!valid(r.width, 4096) || !valid(r.height, 4096) || !valid(r.spp, 65536) ||
        !valid(r.batch, 8) || !r.numerator || !r.denominator)
        fail("Invalid render request");
    msl::Params data;
    readBytes(&data, sizeof data);
    std::vector<uint8_t> volume(SIZE * SIZE * SIZE * 8 / 7 + 8);
    readBytes(volume.data(), SIZE * SIZE * SIZE);
    if (getchar() != EOF)
        fail("Unexpected request payload");
    double t1 = now();
    msl::texture3d<float> tex{};
    tex.size = SIZE;
    size_t bytes = msl::mips(volume.data(), SIZE, tex.offset, &tex.levels);
    double t2 = now();

    // Core's Pass for zero shutter: centre of the absolute frame, no ramp.
    double dt = double(r.denominator) / r.numerator, start = (r.frame + .5) * dt;
    msl::Pass p{r.width, r.height, r.frame, r.seed, 0, 0, r.spp, 16, float(start), 0.f, 0.f,
                float(start), 0.f, 0};
    size_t n = size_t(r.width) * r.height * 3;
    std::vector<float> rgb(n);
    double kernel = 0, upload = 0, readback = 0;
    unsigned dispatches = 0;
#ifdef __CUDACC__
    double u0 = now();
    uint8_t* dvol;
    float* dout;
    CHECK(cudaMalloc(&dvol, bytes));
    CHECK(cudaMalloc(&dout, n * sizeof(float)));
    CHECK(cudaMemcpy(dvol, volume.data(), bytes, cudaMemcpyHostToDevice));
    CHECK(cudaMemset(dout, 0, n * sizeof(float)));
    CHECK(cudaDeviceSynchronize());
    upload = now() - u0;
    tex.data = dvol;
    cudaEvent_t a, b;
    CHECK(cudaEventCreate(&a));
    CHECK(cudaEventCreate(&b));
    dim3 group(16, 8), grid((r.width + 15) / 16, (r.height + 7) / 8);
    for (; p.first < p.spp; p.first += r.batch, ++dispatches) {
        p.count = std::min(r.batch, p.spp - p.first);
        CHECK(cudaEventRecord(a));
        dispatch<<<grid, group>>>(dout, p, data, tex);
        CHECK(cudaGetLastError());
        CHECK(cudaEventRecord(b));
        CHECK(cudaEventSynchronize(b));  // one dispatch in flight, as Core waits
        float ms = 0;
        CHECK(cudaEventElapsedTime(&ms, a, b));
        kernel += ms / 1000.;
    }
    double r0 = now();
    CHECK(cudaMemcpy(rgb.data(), dout, n * sizeof(float), cudaMemcpyDeviceToHost));
    readback = now() - r0;
    size_t freeB = 0, totalB = 0;
    CHECK(cudaMemGetInfo(&freeB, &totalB));
    double device_used = double(totalB - freeB);
#else
    tex.data = volume.data();
    unsigned T = threads();
    for (; p.first < p.spp; p.first += r.batch, ++dispatches) {
        p.count = std::min(r.batch, p.spp - p.first);
        double k0 = now();
        std::vector<std::thread> pool;
        for (unsigned t = 0; t < T; ++t)
            pool.emplace_back([&, t] {
                for (unsigned y = t; y < r.height; y += T)
                    for (unsigned x = 0; x < r.width; ++x)
                        msl::render(rgb.data(), p, data, tex, msl::uint2(x, y));
            });
        for (auto& th : pool)
            th.join();
        kernel += now() - k0;
    }
    double device_used = -1;
#endif
    printf("%s\n", id.c_str());
    double w0 = now();
    if (fwrite(rgb.data(), sizeof(float), n, stdout) != n || fflush(stdout))
        fail("RGB write failed");
    fprintf(stderr,
            "TIMING {\"init\":%.6f,\"request\":%.6f,\"mips\":%.6f,\"upload\":%.6f,\"kernel\":%.6f,"
            "\"dispatches\":%u,\"readback\":%.6f,\"write\":%.6f,\"device_bytes\":%.0f,"
            "\"host\":%.6f}\n",
            init, t1 - t0, t2 - t1, upload, kernel, dispatches, readback, now() - w0, device_used,
            now() - t0);
}

