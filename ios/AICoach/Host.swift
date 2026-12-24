import AVFoundation
import UIKit
import WebKit

/// То, чего нет у страницы внутри приложения: голос, сохранение файла, негаснущий экран.
/// Страница видит объект AiCoachHost с теми же функциями, что и в приложении для Android.
final class Host: NSObject, WKScriptMessageHandler {
    static let name = "aicoach"
    static let script = """
        window.AiCoachHost = {
          canSpeak: () => true,
          speak: (text, language) => webkit.messageHandlers.aicoach.postMessage({ do: "speak", text, language }),
          saveFile: (name, data, type) => webkit.messageHandlers.aicoach.postMessage({ do: "saveFile", name, data, type }),
          keepAwake: (on) => webkit.messageHandlers.aicoach.postMessage({ do: "keepAwake", on }),
        };
        """

    private weak var screen: UIViewController?
    private let voice = AVSpeechSynthesizer()

    init(screen: UIViewController) {
        self.screen = screen
        voice.usesApplicationAudioSession = false // музыка пользователя не прерывается, система сама её приглушает
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let body = message.body as? [String: Any] else { return }
        switch body["do"] as? String {
        case "speak":
            guard let text = body["text"] as? String, let language = body["language"] as? String else { return }
            speak(text, language)
        case "saveFile":
            guard let name = body["name"] as? String, let data = body["data"] as? String, let type = body["type"] as? String else { return }
            save(name, Self.decode(data, type))
        case "keepAwake":
            UIApplication.shared.isIdleTimerDisabled = body["on"] as? Bool ?? false
        default:
            break
        }
    }

    /// Картинка приходит в base64, остальные файлы — обычным текстом.
    static func decode(_ data: String, _ type: String) -> Data? {
        type.hasPrefix("image/") ? Data(base64Encoded: data) : Data(data.utf8)
    }

    private func speak(_ text: String, _ language: String) {
        voice.stopSpeaking(at: .immediate) // опоздавшая фраза хуже пропущенной
        let phrase = AVSpeechUtterance(string: text)
        phrase.voice = AVSpeechSynthesisVoice(language: language)
        phrase.rate = AVSpeechUtteranceDefaultSpeechRate * 1.1
        voice.speak(phrase)
    }

    /// Место выбирает пользователь в системном окне «Поделиться».
    private func save(_ name: String, _ data: Data?) {
        guard let screen, let data, screen.presentedViewController == nil else { return }
        let file = FileManager.default.temporaryDirectory.appendingPathComponent((name as NSString).lastPathComponent)
        do {
            try data.write(to: file, options: .completeFileProtection)
        } catch {
            NSLog("AI-Coach: файл не записан: %@", error.localizedDescription)
            return
        }
        let sheet = UIActivityViewController(activityItems: [file], applicationActivities: nil)
        sheet.completionWithItemsHandler = { _, _, _, _ in try? FileManager.default.removeItem(at: file) }
        sheet.popoverPresentationController?.sourceView = screen.view // нужен на iPad
        sheet.popoverPresentationController?.sourceRect = CGRect(x: screen.view.bounds.midX, y: screen.view.bounds.maxY, width: 0, height: 0)
        screen.present(sheet, animated: true)
    }
}
