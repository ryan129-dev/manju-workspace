// vt_stream WIDTH HEIGHT frames.txt  < input.rgb  > output.rgb
// Each row is one source index or three increasing indices (short exposure).
// The caller maps timestamps and avoids cuts. Both pipes carry encoded RGB24.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <VideoToolbox/VTFrameProcessor.h>
#import <VideoToolbox/VTFrameProcessor_FrameRateConversion.h>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <vector>

using Bytes = std::vector<uint8_t>;
using Frame = VTFrameProcessorFrame *;
using std::runtime_error;

static int dimension(const char *text, int maximum) {
    char *end;
    long value = std::strtol(text, &end, 10);
    if (*end || value < 1 || value > maximum)
        throw runtime_error("图像尺寸无效，宽度须为 1–8192，高度须为 1–4320。");
    return int(value);
}

static runtime_error vtError(const char *message, NSError *error) {
    if (!error) return runtime_error(message);
    return runtime_error(std::string(message) + " (VT " + std::to_string(error.code) + ")");
}

class Interpolator {
    int width, height;
    VTFrameProcessor *processor = nil;
    Frame first = nil, second = nil;
    int pairIndex = -2;
    uint16_t encode[256];
    uint8_t decode[65536];

    void start() {
        if (!MTLCreateSystemDefaultDevice())
            throw runtime_error("无法访问 Metal 设备，请检查图形硬件和运行权限。");
        if (![VTFrameRateConversionConfiguration isSupported])
            throw runtime_error("此设备不支持 VideoToolbox 帧率转换。");
        auto *config = [[VTFrameRateConversionConfiguration alloc]
            initWithFrameWidth:width frameHeight:height usePrecomputedFlow:NO
            qualityPrioritization:VTFrameRateConversionConfigurationQualityPrioritizationQuality
            revision:VTFrameRateConversionConfiguration.defaultRevision];
        if (![config.frameSupportedPixelFormats containsObject:@(kCVPixelFormatType_64RGBAHalf)])
            throw runtime_error("VideoToolbox 不支持此画幅的 RGBA 半精度插帧。");
        processor = [[VTFrameProcessor alloc] init];
        NSError *error = nil;
        if (![processor startSessionWithConfiguration:config error:&error])
            throw vtError("无法启动 VideoToolbox 高质量插帧会话。", error);

        // Half-float storage only. No gamma transform, as in the V3 grade.
        for (int i = 0; i < 256; ++i) {
            __fp16 value = i / 255.f;
            std::memcpy(encode + i, &value, 2);
        }
        for (int i = 0; i < 65536; ++i) {
            uint16_t bits = i;
            __fp16 value;
            std::memcpy(&value, &bits, 2);
            float v = value;
            decode[i] = std::isfinite(v) ? std::lround(255.f * std::clamp(v, 0.f, 1.f)) : 0;
        }
    }

    Frame frame(double index, const uint8_t *source = nullptr) {
        NSDictionary *attrs = @{(__bridge NSString *)kCVPixelBufferIOSurfacePropertiesKey: @{},
                                (__bridge NSString *)kCVPixelBufferMetalCompatibilityKey: @YES};
        CVPixelBufferRef buffer = nullptr;
        if (CVPixelBufferCreate(nullptr, width, height, kCVPixelFormatType_64RGBAHalf,
                                (__bridge CFDictionaryRef)attrs, &buffer) != kCVReturnSuccess)
            throw runtime_error("无法分配插帧图像缓冲区。");
        CVBufferSetAttachment(buffer, kCVImageBufferColorPrimariesKey,
                              kCVImageBufferColorPrimaries_ITU_R_709_2, kCVAttachmentMode_ShouldPropagate);
        CVBufferSetAttachment(buffer, kCVImageBufferTransferFunctionKey,
                              kCVImageBufferTransferFunction_sRGB, kCVAttachmentMode_ShouldPropagate);
        // Only relative order and phase matter. Input time has already been mapped.
        Frame result = [[VTFrameProcessorFrame alloc] initWithBuffer:buffer
            presentationTimeStamp:CMTimeMakeWithSeconds(index / 24., 60000000)];
        CVPixelBufferRelease(buffer); // retained by result
        if (!result) throw runtime_error("无法创建插帧图像。");
        if (source) {
            if (CVPixelBufferLockBaseAddress(result.buffer, 0))
                throw runtime_error("无法写入插帧源图像。");
            auto *base = static_cast<uint8_t *>(CVPixelBufferGetBaseAddress(result.buffer));
            auto stride = CVPixelBufferGetBytesPerRow(result.buffer);
            for (int y = 0; y < height; ++y) {
                auto *row = reinterpret_cast<uint16_t *>(base + y * stride);
                for (int x = 0; x < width; ++x) {
                    *row++ = encode[*source++];
                    *row++ = encode[*source++];
                    *row++ = encode[*source++];
                    *row++ = encode[255];
                }
            }
            CVPixelBufferUnlockBaseAddress(result.buffer, 0);
        }
        return result;
    }

public:
    Interpolator(int w, int h) : width(w), height(h) {}
    ~Interpolator() { [processor endSession]; }

    void interpolate(int index, float phase, const Bytes &a, const Bytes &b, Bytes &output) {
        if (!processor) start();
        // Reset temporal state for every new pair, including after a cut or skip.
        bool samePair = index == pairIndex;
        if (!samePair) {
            first = index == pairIndex + 1 ? second : frame(index, a.data());
            second = frame(index + 1, b.data());
            pairIndex = index;
        }
        Frame dst = frame(double(index) + phase);
        auto mode = samePair ? VTFrameRateConversionParametersSubmissionModeSequentialReferencesUnchanged
                             : VTFrameRateConversionParametersSubmissionModeRandom;
        auto *params = [[VTFrameRateConversionParameters alloc]
            initWithSourceFrame:first nextFrame:second opticalFlow:nil interpolationPhase:@[@(phase)]
            submissionMode:mode destinationFrames:@[dst]];
        NSError *error = nil;
        if (!params || ![processor processWithParameters:params error:&error])
            throw vtError("VideoToolbox 生成中间帧失败。", error);
        auto buffer = dst.buffer;
        if (CVPixelBufferLockBaseAddress(buffer, kCVPixelBufferLock_ReadOnly))
            throw runtime_error("无法读取插帧结果。");
        auto *base = static_cast<const uint8_t *>(CVPixelBufferGetBaseAddress(buffer));
        auto stride = CVPixelBufferGetBytesPerRow(buffer);
        auto *rgb = output.data();
        for (int y = 0; y < height; ++y) {
            auto *row = reinterpret_cast<const uint16_t *>(base + y * stride);
            for (int x = 0; x < width; ++x, row += 4) {
                *rgb++ = decode[row[0]];
                *rgb++ = decode[row[1]];
                *rgb++ = decode[row[2]];
            }
        }
        CVPixelBufferUnlockBaseAddress(buffer, kCVPixelBufferLock_ReadOnly);
    }
};

static void check() {
    // Capability flags alone can be true even when a Metal session cannot run.
    Interpolator vt(1280, 720);
    Bytes source(1280 * 720 * 3, 128), output(source.size());
    vt.interpolate(0, 0.5f, source, source, output);
    if (std::abs(int(output[output.size() / 2]) - 128) > 3)
        throw runtime_error("VideoToolbox 插帧自检未通过。");
}

static bool readFrame(Bytes &frame) {
    size_t n = std::fread(frame.data(), 1, frame.size(), stdin);
    if (std::ferror(stdin)) throw runtime_error("读取 RGB24 输入失败。");
    if (n && n != frame.size()) throw runtime_error("RGB24 输入有不完整的帧。");
    return n != 0;
}

struct Exposure {
    double time[3]{};
    int count = 0;
};

static Exposure parseExposure(const std::string &line, double previous) {
    Exposure samples;
    std::istringstream row(line);
    std::string token;
    while (samples.count < 3 && row >> token) {
        double t;
        std::istringstream number(token);
        if (!(number >> t) || !number.eof() || !std::isfinite(t) || t < 0 || t > INT32_MAX - 1)
            throw runtime_error("帧位置必须是有效的非负数。");
        if (t < previous || (samples.count && t == previous))
            throw runtime_error("帧位置不能倒退，短曝光的前、中、后位置须严格递增。");
        samples.time[samples.count++] = t;
        previous = t;
    }
    if ((samples.count != 1 && samples.count != 3) || (row >> token))
        throw runtime_error("帧位置表每行只允许 1 个位置或 3 个短曝光采样位置。");
    return samples;
}

static float luminance(const uint8_t *rgb) {
    return .265f * rgb[0] + .65f * rgb[1] + .085f * rgb[2];
}

// V3 short shutter. Keep the centre dominant and fade the combined side weight
// from 40% to 8% when a luminance discontinuity suggests disocclusion.
static void shortExposure(const Bytes &before, Bytes &centre, const Bytes &after) {
    for (size_t i = 0; i < centre.size(); i += 3) {
        float diff = std::abs(2 * luminance(&centre[i]) - luminance(&before[i]) - luminance(&after[i]));
        float t = std::clamp((diff - 28.f) / (135.f - 28.f), 0.f, 1.f);
        float weight = .40f - .32f * (t * t * (3 - 2 * t));
        for (size_t c = i; c < i + 3; ++c) {
            float sides = .5f * (before[c] + after[c]);
            centre[c] = uint8_t(centre[c] + (sides - centre[c]) * weight + .5f);
        }
    }
}

static void process(int w, int h, const char *table) {
    std::ifstream input(table);
    if (!input) throw runtime_error("无法打开帧位置表。");
    Interpolator vt(w, h);
    const size_t bytes = size_t(w) * h * 3;
    Bytes ring[2] = {Bytes(bytes), Bytes(bytes)}, result(bytes);
    int latest = -1;
    double previous = -1;
    auto sample = [&](double position) -> const Bytes & {
        int i = int(position);
        float phase = float(position - i);
        if (phase == 1.f) { ++i; phase = 0; }
        while (latest < i + (phase > 0)) {
            ++latest;
            if (!readFrame(ring[latest % 2])) throw runtime_error("帧位置超出输入视频范围。");
        }
        if (phase > 0 && position != previous)
            vt.interpolate(i, phase, ring[i % 2], ring[(i + 1) % 2], result);
        previous = position;
        return phase > 0 ? result : ring[i % 2];
    };

    size_t completed = 0;
    Bytes before, centre;
    std::string line;
    while (std::getline(input, line)) {
        @autoreleasepool {
            auto exposure = parseExposure(line, previous);
            const Bytes *rgb = &sample(exposure.time[0]);
            if (exposure.count == 3) {
                // Later samples reuse the ring and the previous interpolation.
                before = *rgb;
                centre = sample(exposure.time[1]);
                shortExposure(before, centre, sample(exposure.time[2]));
                rgb = &centre;
            }
            if (std::fwrite(rgb->data(), 1, bytes, stdout) != bytes)
                throw runtime_error("无法写入 RGB24 输出。");
            if (++completed % 12 == 0) std::fprintf(stderr, "progress %zu\n", completed);
        }
    }
    if (!input.eof() || !completed) throw runtime_error("帧位置表为空或读取失败。");
    if (std::fflush(stdout)) throw runtime_error("无法完成 RGB24 输出。");
    // A trimmed edit can end before its decoder. Consume the tail to avoid EPIPE.
    while (readFrame(ring[0])) {}
}

int main(int argc, char **argv) {
    @autoreleasepool {
        try {
            if (argc == 2 && !std::strcmp(argv[1], "--check")) check();
            else if (argc == 4) process(dimension(argv[1], 8192), dimension(argv[2], 4320), argv[3]);
            else throw runtime_error("用法：vt_stream WIDTH HEIGHT frames.txt 或 vt_stream --check");
            return 0;
        } catch (const std::exception &e) {
            std::fprintf(stderr, "%s\n", e.what());
            return 1;
        }
    }
}
