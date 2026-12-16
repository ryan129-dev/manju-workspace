// One tightly packed, limited-range BT.709 NV12 frame per input/output sample.
// Reuse GPU buffers after each synchronous submission. No model downloads here.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <VideoToolbox/VTFrameProcessor.h>
#import <VideoToolbox/VTFrameProcessor_LowLatencySuperResolutionScaler.h>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <stdexcept>
#include <vector>

using std::runtime_error;
using Config = VTLowLatencySuperResolutionScalerConfiguration;
constexpr auto pixelFormat = kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange;

static int dimension(const char *s) {
    char *end = nullptr;
    long n = std::strtol(s, &end, 10);
    if (*end || n < 2 || n > 1920 || n % 2) throw runtime_error("超分输入需要偶数尺寸。");
    return int(n);
}

static float factor(int w, int h) {
    auto *factors = [Config supportedScaleFactorsForFrameWidth:w frameHeight:h];
    for (NSNumber *f in factors)
        if (f.floatValue == 2.f) return 2.f;
    for (NSNumber *f in factors)
        if (f.floatValue == 1.5f && w % 4 == 0 && h % 4 == 0) return 1.5f;
    throw runtime_error("本机超分不支持这个画幅。");
}

class Surface {
    CVPixelBufferRef buffer = nullptr;
    int width, height;
public:
    Surface(int w, int h, NSDictionary *attrs) : width(w), height(h) {
        NSMutableDictionary *options = [attrs mutableCopy];
        options[(__bridge NSString *)kCVPixelBufferMetalCompatibilityKey] = @YES;
        if (CVPixelBufferCreate(nullptr, w, h, pixelFormat, (__bridge CFDictionaryRef)options, &buffer) != kCVReturnSuccess)
            throw runtime_error("无法分配超分缓冲区。");
        CVBufferSetAttachment(buffer,kCVImageBufferColorPrimariesKey,kCVImageBufferColorPrimaries_ITU_R_709_2,kCVAttachmentMode_ShouldPropagate);
        CVBufferSetAttachment(buffer,kCVImageBufferTransferFunctionKey,kCVImageBufferTransferFunction_ITU_R_709_2,kCVAttachmentMode_ShouldPropagate);
        CVBufferSetAttachment(buffer,kCVImageBufferYCbCrMatrixKey,kCVImageBufferYCbCrMatrix_ITU_R_709_2,kCVAttachmentMode_ShouldPropagate);
    }
    ~Surface() {CVPixelBufferRelease(buffer);}
    void copy(uint8_t *data, bool reading) {
        const auto flags = reading ? kCVPixelBufferLock_ReadOnly : 0;
        if (CVPixelBufferLockBaseAddress(buffer,flags)) throw runtime_error("无法访问超分像素。");
        for (int plane = 0; plane < 2; plane++) {
            auto *row = static_cast<uint8_t *>(CVPixelBufferGetBaseAddressOfPlane(buffer,plane));
            const auto stride = CVPixelBufferGetBytesPerRowOfPlane(buffer,plane);
            for (int y=0; y < (height >> plane); y++, row+=stride, data+=width) {
                if (reading) std::memcpy(data,row,width);
                else std::memcpy(row,data,width);
            }
        }
        CVPixelBufferUnlockBaseAddress(buffer,flags);
        if (!reading) CVPixelBufferFillExtendedPixels(buffer);
    }
    VTFrameProcessorFrame *frame(int64_t index) {
        return [[VTFrameProcessorFrame alloc] initWithBuffer:buffer presentationTimeStamp:CMTimeMake(index,60)];
    }
};

static void process(int w, int h, bool test) {
    if (!MTLCreateSystemDefaultDevice() || ![Config isSupported])
        throw runtime_error("当前设备无法使用系统超分。");
    float scale = factor(w,h);
    int dw = int(w*scale), dh = int(h*scale);
    auto *cfg = [[Config alloc] initWithFrameWidth:w frameHeight:h scaleFactor:scale];
    if (![cfg.frameSupportedPixelFormats containsObject:@(pixelFormat)])
        throw runtime_error("系统超分不支持 NV12 格式。");
    VTFrameProcessor *processor = [[VTFrameProcessor alloc] init];
    NSError *error = nil;
    if (![processor startSessionWithConfiguration:cfg error:&error])
        throw runtime_error("系统超分启动失败 (VT " + std::to_string(error.code) + ")");
    Surface in(w,h,cfg.sourcePixelBufferAttributes), out(dw,dh,cfg.destinationPixelBufferAttributes);
    std::vector<uint8_t> src(w*h*3/2,128), dst(dw*dh*3/2);
    int64_t n=0;
    while (true) {
        @autoreleasepool {
            if (!test) {
                auto count = std::fread(src.data(),1,src.size(),stdin);
                if (!count && std::feof(stdin) && n) break;
                if (count != src.size()) throw runtime_error("超分源帧不完整。");
            }
            in.copy(src.data(),false);
            auto *params = [[VTLowLatencySuperResolutionScalerParameters alloc]
                initWithSourceFrame:in.frame(n) destinationFrame:out.frame(n)];
            error = nil;
            if (!params || ![processor processWithParameters:params error:&error])
                throw runtime_error("系统超分处理失败 (VT " + std::to_string(error.code) + ")");
            out.copy(dst.data(),true);
            if (test) {
                if (dst[dw*dh/2] < 80) throw runtime_error("系统超分自检异常。");
                break;
            }
            if (std::fwrite(dst.data(),1,dst.size(),stdout) != dst.size()) throw runtime_error("超分输出写入失败。");
            if (++n % 8 == 0) std::fprintf(stderr,"progress %lld\n",(long long)n);
        }
    }
    [processor endSession];
    if (std::fflush(stdout)) throw runtime_error("超分输出中断。");
}

int main(int argc, char **argv) {
    @autoreleasepool {
        try {
            if (argc == 2 && !std::strcmp(argv[1],"--check")) process(854,480,true);
            else if (argc==4 && !std::strcmp(argv[1],"--factor"))
                std::printf("%.1f\n",factor(dimension(argv[2]),dimension(argv[3])));
            else if (argc==3) process(dimension(argv[1]),dimension(argv[2]),false);
            else throw runtime_error("需要输入视频宽高。");
            return 0;
        } catch (const std::exception &e) {
            std::fprintf(stderr,"%s\n",e.what());
            return 1;
        }
    }
}
