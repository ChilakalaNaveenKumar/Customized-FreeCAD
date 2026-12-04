// Speech-to-text helper for the FreeCAD AI chat: prints JSON lines
// {"status"|"partial"|"final"|"error": ...} on stdout. Build with build.sh.
import AVFoundation
import Darwin
import Foundation
import Speech

setvbuf(stdout, nil, _IOLBF, 0)

func emit(_ obj: [String: Any]) {
    guard let d = try? JSONSerialization.data(withJSONObject: obj),
          let s = String(data: d, encoding: .utf8) else { return }
    print(s)
    fflush(stdout)
}

let args = Set(CommandLine.arguments.dropFirst())

// macOS asks the "responsible" app (FreeCAD) for mic/speech consent; FreeCAD has no usage strings,
// so re-spawn ourselves disclaimed: the prompt and the grant then belong to this helper.
typealias DisclaimFn = @convention(c) (UnsafeMutablePointer<posix_spawnattr_t?>, Int32) -> Int32
var childPid: pid_t = 0

func runDisclaimed() -> Int32? {
    guard let sym = dlsym(UnsafeMutableRawPointer(bitPattern: -2), "responsibility_spawnattrs_setdisclaim"),
          let exe = Bundle.main.executablePath else { return nil }
    var attr: posix_spawnattr_t? = nil
    posix_spawnattr_init(&attr)
    defer { posix_spawnattr_destroy(&attr) }
    guard unsafeBitCast(sym, to: DisclaimFn.self)(&attr, 1) == 0 else { return nil }
    setenv("AICAD_LISTEN_CHILD", "1", 1)
    let argv: [UnsafeMutablePointer<CChar>?] = ([exe] + CommandLine.arguments.dropFirst()).map { strdup($0) } + [nil]
    defer { argv.forEach { free($0) } }
    for sig in [SIGTERM, SIGINT, SIGHUP] {
        signal(sig) { s in if childPid > 0 { kill(childPid, s) } }
    }
    guard posix_spawn(&childPid, exe, nil, &attr, argv, environ) == 0 else { return nil }
    var status: Int32 = 0
    while waitpid(childPid, &status, 0) == -1 && errno == EINTR {}
    let code = status & 0x7f == 0 ? (status >> 8) & 0xff : 128 + (status & 0x7f)
    return code
}

if getenv("AICAD_LISTEN_CHILD") == nil && !args.contains("--no-disclaim") {
    if let code = runDisclaimed() { exit(code) }
    // spawn failed: carry on in-process (prompt may then be attributed to the parent app)
}

func speechStatusName(_ s: SFSpeechRecognizerAuthorizationStatus) -> String {
    switch s {
    case .authorized: return "authorized"
    case .denied: return "denied"
    case .restricted: return "restricted"
    case .notDetermined: return "not_determined"
    @unknown default: return "unknown"
    }
}

func micStatusName(_ s: AVAuthorizationStatus) -> String {
    switch s {
    case .authorized: return "authorized"
    case .denied: return "denied"
    case .restricted: return "restricted"
    case .notDetermined: return "not_determined"
    @unknown default: return "unknown"
    }
}

func makeRecognizer() -> SFSpeechRecognizer? {
    SFSpeechRecognizer(locale: Locale.current) ?? SFSpeechRecognizer(locale: Locale(identifier: "en-US"))
}

final class Listener {
    let engine = AVAudioEngine()
    var recognizer: SFSpeechRecognizer?
    var request: SFSpeechAudioBufferRecognitionRequest?
    var task: SFSpeechRecognitionTask?
    var lastText = ""
    var started = false
    var stopping = false
    var done = false
    var silenceItem: DispatchWorkItem?
    let silenceSeconds = 2.0
    let noPrompt = args.contains("--no-prompt")
    let dry = args.contains("--dry")

    func finish(_ code: Int32) {
        if done { return }
        done = true
        if engine.isRunning { engine.stop() }
        task?.cancel()
        exit(code)
    }

    func fail(_ code: String, _ msg: String) {
        emit(["error": msg, "code": code])
        finish(2)
    }

    func start() {
        if dry {
            started = true
            emit(["status": "listening", "dry": true])
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { self.gotText("hello world", final: false) }
            return
        }
        checkSpeech()
    }

    func checkSpeech() {
        switch SFSpeechRecognizer.authorizationStatus() {
        case .authorized: checkMic()
        case .notDetermined:
            if noPrompt { return fail("speech_not_determined", "Speech Recognition permission has not been asked yet.") }
            SFSpeechRecognizer.requestAuthorization { _ in DispatchQueue.main.async { self.afterSpeechPrompt() } }
        case .restricted: fail("speech_restricted", "Speech Recognition is restricted on this Mac (Screen Time or a profile).")
        default: fail("speech_denied", "Speech Recognition permission is off for AI CAD Voice.")
        }
    }

    func afterSpeechPrompt() {
        if SFSpeechRecognizer.authorizationStatus() == .authorized { checkMic() }
        else { fail("speech_denied", "Speech Recognition permission was not granted.") }
    }

    func checkMic() {
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized: begin()
        case .notDetermined:
            if noPrompt { return fail("mic_not_determined", "Microphone permission has not been asked yet.") }
            AVCaptureDevice.requestAccess(for: .audio) { ok in
                DispatchQueue.main.async { ok ? self.begin() : self.fail("mic_denied", "Microphone permission was not granted.") }
            }
        case .restricted: fail("mic_restricted", "Microphone access is restricted on this Mac.")
        default: fail("mic_denied", "Microphone permission is off for AI CAD Voice.")
        }
    }

    func begin() {
        if stopping { return finish(0) }
        guard let rec = makeRecognizer() else {
            return fail("unavailable", "No speech recognizer for language \(Locale.current.identifier).")
        }
        guard rec.isAvailable else {
            return fail("unavailable", "Speech recognition is unavailable right now (Siri/Dictation off or no on-device model).")
        }
        recognizer = rec
        let req = SFSpeechAudioBufferRecognitionRequest()
        req.shouldReportPartialResults = true
        req.addsPunctuation = true
        if rec.supportsOnDeviceRecognition { req.requiresOnDeviceRecognition = true }
        request = req

        let input = engine.inputNode
        let fmt = input.outputFormat(forBus: 0)
        guard fmt.sampleRate > 0, fmt.channelCount > 0 else { return fail("no_input", "No microphone input device found.") }
        input.installTap(onBus: 0, bufferSize: 1024, format: fmt) { buf, _ in req.append(buf) }
        engine.prepare()
        do { try engine.start() } catch {
            return fail("audio", "Could not start the microphone: \(error.localizedDescription)")
        }
        task = rec.recognitionTask(with: req) { result, error in
            DispatchQueue.main.async { self.handle(result, error) }
        }
        started = true
        emit(["status": "listening", "on_device": req.requiresOnDeviceRecognition, "locale": rec.locale.identifier])
        DispatchQueue.main.asyncAfter(deadline: .now() + 10) { if self.lastText.isEmpty { self.stop() } }
        DispatchQueue.main.asyncAfter(deadline: .now() + 120) { self.stop() }
    }

    func handle(_ result: SFSpeechRecognitionResult?, _ error: Error?) {
        if done { return }
        if let r = result {
            gotText(r.bestTranscription.formattedString, final: r.isFinal)
            if r.isFinal { return }
        }
        if let e = error as NSError? {
            // 1110 = no speech detected, 301/216 = cancelled after endAudio: both just end the take
            if stopping || [1110, 301, 216].contains(e.code) {
                emit(["final": lastText]); return finish(0)
            }
            fail("recognition", "Speech recognition failed: \(e.localizedDescription) (\(e.domain) \(e.code))")
        }
    }

    func gotText(_ text: String, final: Bool) {
        if final {
            emit(["final": text])
            return finish(0)
        }
        if text != lastText {
            lastText = text
            emit(["partial": text])
        }
        silenceItem?.cancel()
        let item = DispatchWorkItem { self.stop() }
        silenceItem = item
        DispatchQueue.main.asyncAfter(deadline: .now() + silenceSeconds, execute: item)
    }

    func stop() {
        if stopping || done { return }
        stopping = true
        if !started { return }  // begin() exits once a pending permission prompt returns
        if dry { emit(["final": lastText]); return finish(0) }
        if engine.isRunning {
            engine.stop()
            engine.inputNode.removeTap(onBus: 0)
        }
        request?.endAudio()
        DispatchQueue.main.asyncAfter(deadline: .now() + 3) {
            emit(["final": self.lastText]); self.finish(0)
        }
    }
}

if args.contains("--check") {
    let rec = makeRecognizer()
    emit(["status": "check",
          "speech": speechStatusName(SFSpeechRecognizer.authorizationStatus()),
          "microphone": micStatusName(AVCaptureDevice.authorizationStatus(for: .audio)),
          "recognizer": rec != nil, "available": rec?.isAvailable ?? false,
          "on_device": rec?.supportsOnDeviceRecognition ?? false,
          "locale": rec?.locale.identifier ?? Locale.current.identifier])
    exit(0)
}

let listener = Listener()
var sources: [DispatchSourceProtocol] = []
for sig in [SIGTERM, SIGINT, SIGHUP] {
    signal(sig, SIG_IGN)
    let s = DispatchSource.makeSignalSource(signal: sig, queue: .main)
    s.setEventHandler { listener.stop() }
    s.resume()
    sources.append(s)
}
// stdin closing (the app quit or closed the pipe) also stops; a tty or /dev/null stdin is ignored
var st = stat()
if fstat(0, &st) == 0 && (st.st_mode & S_IFMT) == S_IFIFO {
    let s = DispatchSource.makeReadSource(fileDescriptor: 0, queue: .main)
    s.setEventHandler {
        var buf = [UInt8](repeating: 0, count: 256)
        if read(0, &buf, buf.count) <= 0 { s.cancel(); listener.stop() }
    }
    s.resume()
    sources.append(s)
}
let parent = getppid()
let watchdog = DispatchSource.makeTimerSource(queue: .main)
watchdog.schedule(deadline: .now() + 1, repeating: 1)
watchdog.setEventHandler { if getppid() != parent { listener.stop() } }
watchdog.resume()

DispatchQueue.main.async { listener.start() }
dispatchMain()
