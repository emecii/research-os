// A numeric RPC, never a general shader compiler. Only this signed helper's
// constant source reaches Metal. Caller-provided buffers are data, not code.
import Foundation
import Metal

private let kernel = """
#include <metal_stdlib>
using namespace metal;
kernel void numeric(device const float *a [[buffer(0)]],
                    device const float *b [[buffer(1)]],
                    device float *out [[buffer(2)]],
                    constant uint4 &params [[buffer(3)]],
                    uint id [[thread_position_in_grid]]) {
    if (id >= params.y) return;
    if (params.x == 0) out[id] = a[id] + b[id];
    else if (params.x == 1) out[id] = a[id] - b[id];
    else if (params.x == 2) out[id] = a[id] * b[id];
    else {
        const uint k = params.z, n = params.w;
        const uint row = id / n, col = id % n;
        float sum = 0.0f;
        for (uint i = 0; i < k; ++i) sum += a[row * k + i] * b[i * n + col];
        out[id] = sum;
    }
}
"""

private struct Input: Decodable {
    let operation: String
    let a, b: [Float]
    let shape: [Int]?
}
private struct Receipt: Encodable {
    let runtime = "metal:1"
    let precision = "float32"
    let device, operation: String
    let output: [Float]
    let elapsed, gpu_ms: Double
}
private enum Failure: String, Error {
    case input = "Expected bounded finite float32 arrays and matching dimensions."
    case hardware = "Metal device unavailable. No CPU fallback."
    case dispatch = "Metal could not complete the requested operation."
    case overflow = "Metal returned a non-finite value."
}

private func readRequest() throws -> Input {
    let limit = 16 * 1024 * 1024
    var data = Data()
    while let chunk = try FileHandle.standardInput.read(upToCount: 65536), !chunk.isEmpty {
        guard data.count + chunk.count <= limit else { throw Failure.input }
        data.append(chunk)
    }
    guard let body = try? JSONSerialization.jsonObject(with: data) as? [String:Any],
          let req = try? JSONDecoder().decode(Input.self, from: data),
          Set(body.keys) == (req.operation == "matmul" ? ["operation","a","b","shape"] : ["operation","a","b"]),
          (1...262144).contains(req.a.count), (1...262144).contains(req.b.count),
          req.a.allSatisfy({ $0.isFinite }), req.b.allSatisfy({ $0.isFinite })
    else { throw Failure.input }
    return req
}

private func dispatch(_ req: Input) throws -> Receipt {
    let start = ProcessInfo.processInfo.systemUptime
    guard let op = ["add","subtract","multiply","matmul"].firstIndex(of: req.operation) else {
        throw Failure.input
    }
    var k = 1, n = 1, count = req.a.count
    if op == 3 {
        guard let s = req.shape, s.count == 3, s.allSatisfy({ (1...512).contains($0) }),
              req.a.count == s[0]*s[1], req.b.count == s[1]*s[2]
        else { throw Failure.input }
        k = s[1]; n = s[2]; count = s[0]*n
    } else if req.a.count != req.b.count { throw Failure.input }

    guard let device = MTLCreateSystemDefaultDevice() else { throw Failure.hardware }
    let options = MTLCompileOptions()
    if #available(macOS 15.0, *) { options.mathMode = .safe }
    else { options.fastMathEnabled = false }
    guard let library = try? device.makeLibrary(source: kernel, options: options),
          let fn = library.makeFunction(name: "numeric"),
          let pipeline = try? device.makeComputePipelineState(function: fn),
          let queue = device.makeCommandQueue(), let cmd = queue.makeCommandBuffer(),
          let encoder = cmd.makeComputeCommandEncoder(),
          let a = device.makeBuffer(bytes: req.a, length: req.a.count*4, options: .storageModeShared),
          let b = device.makeBuffer(bytes: req.b, length: req.b.count*4, options: .storageModeShared),
          let result = device.makeBuffer(length: count*4, options: .storageModeShared)
    else { throw Failure.dispatch }
    var params = SIMD4<UInt32>(UInt32(op), UInt32(count), UInt32(k), UInt32(n))
    encoder.setComputePipelineState(pipeline)
    encoder.setBuffer(a, offset: 0, index: 0)
    encoder.setBuffer(b, offset: 0, index: 1)
    encoder.setBuffer(result, offset: 0, index: 2)
    encoder.setBytes(&params, length: MemoryLayout.size(ofValue: params), index: 3)
    let width = min(256, pipeline.maxTotalThreadsPerThreadgroup)
    encoder.dispatchThreadgroups(MTLSize(width: (count + width - 1)/width, height: 1, depth: 1),
                                 threadsPerThreadgroup: MTLSize(width: width, height: 1, depth: 1))
    encoder.endEncoding()
    cmd.commit()
    cmd.waitUntilCompleted()
    guard cmd.status == .completed, cmd.error == nil else { throw Failure.dispatch }
    let values = Array(UnsafeBufferPointer(start: result.contents().assumingMemoryBound(to: Float.self), count: count))
    guard values.allSatisfy({ $0.isFinite }) else { throw Failure.overflow }
    return Receipt(device: device.name, operation: req.operation, output: values,
                   elapsed: ProcessInfo.processInfo.systemUptime - start,
                   gpu_ms: max(0, cmd.gpuEndTime - cmd.gpuStartTime)*1000)
}

do {
    let receipt = try dispatch(readRequest())
    FileHandle.standardOutput.write(try JSONEncoder().encode(receipt))
} catch {
    let message = (error as? Failure)?.rawValue ?? Failure.input.rawValue
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(1)
}
