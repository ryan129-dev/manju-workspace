// Only receives images and audio decoded locally by the workbench, never a URL.
import CoreMedia
import Foundation
import SoundAnalysis
import Vision

final class AudioResults: NSObject, SNResultsObserving {
    var windows = [[String: Any]]()
    func request(_ request: SNRequest, didProduce result: SNResult) {
        guard let r = result as? SNClassificationResult else { return }
        let labels = Dictionary(uniqueKeysWithValues: r.classifications.prefix(8).map {
            ($0.identifier, $0.confidence)
        })
        windows.append(["start": r.timeRange.start.seconds, "labels": labels])
    }
    func request(_ request: SNRequest, didFailWithError error: Error) { windows.removeAll() }
}

func sound(_ path: String) throws -> [[String: Any]] {
    let obs = AudioResults()
    let analyzer = try SNAudioFileAnalyzer(url: URL(fileURLWithPath: path))
    let request = try SNClassifySoundRequest(classifierIdentifier: .version1)
    request.overlapFactor = 0.5
    try analyzer.add(request, withObserver: obs)
    analyzer.analyze()
    return obs.windows
}

func inspect(_ path: String) -> [String: Any] {
    let handler = VNImageRequestHandler(url: URL(fileURLWithPath: path), options: [:])
    let faces = VNDetectFaceRectanglesRequest()
    let people = VNDetectHumanRectanglesRequest()
    people.upperBodyOnly = true
    let classes = VNClassifyImageRequest()
    // A classifier may be unavailable even when another one succeeds.
    try? handler.perform([faces])
    try? handler.perform([people])
    try? handler.perform([classes])
    var data: [String: Any] = [:]
    let heads = faces.results?.filter { $0.confidence >= 0.5 }.map { $0.boundingBox }
    let bodies = people.results?.filter { $0.confidence >= 0.6 }.map { $0.boundingBox }
    if let boxes = heads {
        data["faces"] = boxes.count
        data["faceHeight"] = boxes.map { $0.height }.max() ?? 0
    }
    if let boxes = bodies { data["people"] = boxes.count }
    let visible = (heads?.count ?? 0) >= (bodies?.count ?? 0) ? heads : bodies
    data["centers"] = (visible ?? []).map { $0.midX }.sorted()
    if let found = classes.results {
        data["labels"] = found.prefix(16).filter { $0.confidence >= 0.2 }.map { $0.identifier }
    }
    return data
}

let args = CommandLine.arguments
let report: Any
if args[1] == "sound" {
    report = try sound(args[2])
} else {
    report = args.dropFirst(2).map { path in autoreleasepool { inspect(path) } }
}
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: report))
