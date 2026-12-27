import Foundation
#if canImport(FoundationModels)
import FoundationModels
#endif

struct StudioFailure: LocalizedError {
  var errorDescription: String?
  init(_ message: String) { errorDescription = message }
}

@MainActor
final class LocalTurn {
  private var child: Process?
  private var current: Task<String, Error>?
  var running: Bool { current != nil }

  var appleAvailable: Bool {
    #if canImport(FoundationModels)
    if #available(macOS 26, *) { return SystemLanguageModel.default.isAvailable }
    #endif
    return false
  }

  func cancel() {
    current?.cancel()
    if let child, child.isRunning { child.terminate() }
  }

  typealias Progress = @MainActor @Sendable (String) -> Void
  func adapter(_ name:String,_ request:[String:Any],progress:Progress? = nil) async throws -> [String:Any] {
    let data = try JSONSerialization.data(withJSONObject:request)
    let result = try await perform(name,data,scriptName:name,progress:progress)
    guard let output = try JSONSerialization.jsonObject(with:Data(result.utf8)) as? [String:Any] else {
      throw StudioFailure("Unexpected response from the local adapter.")
    }
    if let error = output["error"] as? String { throw StudioFailure(String(error.prefix(420))) }
    return output
  }

  func run(_ harness: String, _ messages: [[String: String]]) async throws -> String {
    guard current == nil, (1...200).contains(messages.count),
      messages.allSatisfy({ Set($0.keys) == ["role","text"] && ["user","assistant","note"].contains($0["role"]) }),
      messages.reduce(0, { $0 + ($1["text"]?.unicodeScalars.count ?? 0) }) <= 128000
    else { throw StudioFailure("Finish the current turn and use at most 200 messages and 128,000 characters.") }
    let data = try JSONSerialization.data(withJSONObject: ["messages":messages,"harness":harness])
    return try await perform(harness,data,scriptName:"local_turn")
  }

  private func perform(_ harness:String,_ data:Data,scriptName:String,progress:Progress? = nil) async throws -> String {
    guard current == nil else { throw StudioFailure("Wait for the current request to finish.") }
    let task = Task<String, Error> {
      try Task.checkCancellation()
      if harness == "apple" {
        #if canImport(FoundationModels)
        if #available(macOS 26, *), appleAvailable {
          let model = LanguageModelSession(instructions:"Answer the last research question concisely using the supplied context. Flag uncertainty and missing evidence.")
          do { return try await model.respond(to:String(decoding:data,as:UTF8.self)).content }
          catch { throw StudioFailure("The on-device model couldn't complete this turn. Try a shorter conversation.") }
        }
        #endif
        throw StudioFailure("The on-device model is unavailable. Check Apple Intelligence in System Settings.")
      }
      guard let python = Tools.python,
        let script = Bundle.main.url(forResource:scriptName,withExtension:"py",subdirectory:"runner")
      else { throw StudioFailure("Install Python 3.11+ and sign in to the selected tool.") }
      let process = Process(), input = Pipe(), output = Pipe()
      process.executableURL = URL(fileURLWithPath:python)
      process.arguments = ["-I","-B","-u",script.path]
      process.environment = ["PATH":Tools.dirs.joined(separator:":"),"HOME":NSHomeDirectory(),
        "LANG":"en_US.UTF-8","TMPDIR":NSTemporaryDirectory(),"USER":NSUserName()]
      process.currentDirectoryURL = FileManager.default.temporaryDirectory
      process.standardInput = input
      process.standardOutput = output
      let events = Pipe()
      if progress != nil {
        process.environment?["STUDIO_PROGRESS"] = "1"
        process.standardError = events
      } else { process.standardError = FileHandle.nullDevice }
      try process.run()
      child = process
      if let progress {
        // Drain separately so activity never blocks stdin or the final JSON response.
        DispatchQueue.global(qos:.utility).async {
          var pending = Data()
          while true {
            let chunk = events.fileHandleForReading.availableData
            if chunk.isEmpty { break }
            pending.append(chunk)
            while let end = pending.firstIndex(of:10) {
              let stage = String(decoding:pending[..<end],as:UTF8.self)
              pending.removeSubrange(...end)
              if ["started","accepted","activity","receiving","opened","resumed","sandbox","command","commandDone","commandFailed","commentary","denied","final","plan","usage","generating1","generating2","generating3","executing1","executing2","executing3","replaying","evaluating"].contains(stage) {
                Task { @MainActor in progress(stage) }
              }
            }
            if pending.count > 256 { pending.removeAll() }
          }
        }
      }
      return try await withCheckedThrowingContinuation { continuation in
        DispatchQueue.global(qos:.userInitiated).async {
          let writer = input.fileHandleForWriting
          try? writer.write(contentsOf:data)
          try? writer.close()
          let bytes = output.fileHandleForReading.readDataToEndOfFile()
          process.waitUntilExit()
          if process.terminationStatus == 0 || scriptName != "local_turn", let result = String(data:bytes,encoding:.utf8), !result.isEmpty {
            continuation.resume(returning:result.trimmingCharacters(in:.whitespacesAndNewlines))
          } else {
            continuation.resume(throwing:StudioFailure("No answer received. Check your connection, CLI sign-in and model access. Your notes stay on this Mac."))
          }
        }
      }
    }
    current = task
    defer { current = nil; child = nil }
    do {
      let result = try await task.value
      if task.isCancelled { throw CancellationError() }
      return result
    } catch {
      if task.isCancelled { throw StudioFailure("Turn stopped.") }
      throw error
    }
  }
}
