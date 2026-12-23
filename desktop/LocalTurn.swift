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

  func run(_ harness: String, _ messages: [[String: String]]) async throws -> String {
    guard current == nil, (1...200).contains(messages.count),
      messages.allSatisfy({ Set($0.keys) == ["role","text"] && ["user","assistant","note"].contains($0["role"]) }),
      messages.reduce(0, { $0 + ($1["text"]?.unicodeScalars.count ?? 0) }) <= 128000
    else { throw StudioFailure("Finish the current turn and use at most 200 messages and 128,000 characters.") }
    let data = try JSONSerialization.data(withJSONObject: ["messages":messages,"harness":harness])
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
      guard ["codex","claude"].contains(harness), let python = Tools.python,
        !Tools.paths(harness).isEmpty,
        let script = Bundle.main.url(forResource:"local_turn",withExtension:"py",subdirectory:"runner")
      else { throw StudioFailure("Install Python 3.11+ and sign in to the selected tool.") }
      let process = Process(), input = Pipe(), output = Pipe()
      process.executableURL = URL(fileURLWithPath:python)
      process.arguments = ["-I","-B","-u",script.path]
      process.environment = ["PATH":Tools.dirs.joined(separator:":"),"HOME":NSHomeDirectory(),
        "LANG":"en_US.UTF-8","TMPDIR":NSTemporaryDirectory(),"USER":NSUserName()]
      process.currentDirectoryURL = FileManager.default.temporaryDirectory
      process.standardInput = input
      process.standardOutput = output
      process.standardError = FileHandle.nullDevice
      try process.run()
      child = process
      return try await withCheckedThrowingContinuation { continuation in
        DispatchQueue.global(qos:.userInitiated).async {
          let writer = input.fileHandleForWriting
          try? writer.write(contentsOf:data)
          try? writer.close()
          let bytes = output.fileHandleForReading.readDataToEndOfFile()
          process.waitUntilExit()
          if process.terminationStatus == 0, let result = String(data:bytes,encoding:.utf8), !result.isEmpty {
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
