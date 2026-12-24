import WebKit
import XCTest

@testable import AICoach

/// Проверки идут в настоящем приложении: страница, модель распознавания и мост работают внутри него.
@MainActor
final class AppTests: XCTestCase {
    private var screen: WebViewController!

    override func setUp() async throws {
        continueAfterFailure = false
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.first as? UIWindowScene)
        screen = try XCTUnwrap(scene.windows.first?.rootViewController as? WebViewController)
        try await wait("document.querySelector('h1') !== null", 30)
    }

    func testFilesStayInsideTheApp() {
        let files = AppFiles(root: URL(fileURLWithPath: "/app/dist"))
        XCTAssertEqual(files.file(for: AppFiles.home)?.path, "/app/dist/index.html")
        XCTAssertNil(files.file(for: URL(string: "aicoach://app/../secret.txt")!))
        XCTAssertNil(files.file(for: URL(string: "aicoach://app/%2e%2e/secret.txt")!))
        XCTAssertNil(files.file(for: URL(string: "aicoach://other/index.html")!))
        XCTAssertNil(files.file(for: URL(string: "https://app/index.html")!))
        XCTAssertEqual(AppFiles.type(of: URL(fileURLWithPath: "a.wasm")), "application/wasm")
        XCTAssertEqual(AppFiles.type(of: URL(fileURLWithPath: "a.js")), "text/javascript")
        XCTAssertEqual(Host.decode("0JA=", "image/png"), Data([0xD0, 0x90]))
        XCTAssertEqual(Host.decode("А", "text/csv"), Data([0xD0, 0x90]))
    }

    func testDemonstrationCountsAndSaves() async throws {
        try await open("home", "Главная")
        try await shot("01-home")
        try await open("exercises", "Упражнения")
        try await shot("02-exercises")
        try await open("train/squat", "Тренировка")
        try await shot("03-train")
        try await press("Посмотреть демонстрацию")
        try await wait("Number(document.querySelector('.counter strong')?.textContent) >= 3", 60)
        try await shot("04-demo")
        try await press("Завершить")
        try await wait("document.querySelector('h1')?.textContent === 'Подход завершён'", 10)
        try await shot("05-result")
        try await open("history", "Прогресс")
        try await wait("document.body.innerText.includes('синтетические данные')", 10)
        try await shot("06-history")
        try await open("home", "Главная")
        try await shot("09-home-again")
    }

    func testBodyAndArenaAreDrawn() async throws {
        try await open("exercise/squat", "Приседания")
        try await wait("document.querySelector('.gauge strong')?.textContent.includes('°')", 60)
        try await press("Разобрать")
        try await Task.sleep(nanoseconds: 2_500_000_000)
        try await shot("10-body")
        try await open("course/ready-obstacles", "Полоса препятствий")
        try await wait("[...document.querySelectorAll('button')].some((b) => b.innerText.trim() === 'Пройти' && !b.disabled)", 30)
        try await Task.sleep(nanoseconds: 2_500_000_000)
        try await shot("11-arena")
    }

    /// В симуляторе камеры нет: приложение должно сказать об этом, а не зависнуть.
    func testMissingCameraIsExplained() async throws {
        try await open("train/squat", "Тренировка")
        try await press("Включить камеру и начать")
        try await wait("/Камера не найдена|Камера не отвечает|Камера не включилась|Нет доступа к камере/.test(document.body.innerText)", 30)
        try await shot("07-no-camera")
        try await press("Назад")
    }

    /// Настоящее распознавание в WebKit: тот же ролик, что разбирают программа для компьютера и браузерные проверки.
    func testVideoIsCountedByTheRealModel() async throws {
        let movie = try XCTUnwrap(Bundle(for: Self.self).url(forResource: "squat_548443", withExtension: "mp4"), "нет ролика")
        try await open("video/squat", "Разбор видео")
        _ = try await screen.web.callAsyncJavaScript(
            """
            const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
            const files = new DataTransfer();
            files.items.add(new File([bytes], "squat.mp4", { type: "video/mp4" }));
            const input = document.getElementById("video-file");
            input.files = files.files;
            input.dispatchEvent(new Event("change", { bubbles: true }));
            """, arguments: ["data": try Data(contentsOf: movie).base64EncodedString()], contentWorld: .page)
        try await wait("document.querySelector('.viewer-bar') !== null", 20)
        try await wait("document.querySelector('.viewer-bar') === null", 400)
        try await shot("08-video")
        let text = try await screen.web.evaluateJavaScript("document.querySelector('main').innerText") as? String ?? ""
        print("Итог разбора: \(text)")
        let count = try await screen.web.evaluateJavaScript("document.querySelector('.metric strong')?.textContent ?? ''") as? String
        XCTAssertEqual(count, "2", text)
    }

    private func open(_ page: String, _ title: String) async throws {
        _ = try await screen.web.evaluateJavaScript("location.hash = '#/\(page)'; true")
        try await wait("document.querySelector('h1')?.textContent === '\(title)'", 15)
    }

    private func press(_ name: String) async throws {
        let script = "[...document.querySelectorAll('button')].find((b) => b.innerText.trim() === '\(name)')"
        try await wait("\(script) !== undefined", 15)
        _ = try await screen.web.evaluateJavaScript("\(script).click(); true")
    }

    private func wait(_ condition: String, _ seconds: Double, line: UInt = #line) async throws {
        let end = Date().addingTimeInterval(seconds)
        while Date() < end {
            if try await screen.web.evaluateJavaScript("Boolean(\(condition))") as? Bool == true { return }
            try await Task.sleep(nanoseconds: 200_000_000)
        }
        try? await shot("99-failed")
        let page = try? await screen.web.evaluateJavaScript("document.body.innerHTML.replace(/<svg.*?<\\/svg>/gs, '').replace(/\\s+/g, ' ').slice(-1500)") as? String
        XCTFail("Не дождались: \(condition)\nНа экране: \(page ?? "")", line: line)
        throw CancellationError()
    }

    private func shot(_ name: String) async throws {
        try await Task.sleep(nanoseconds: 700_000_000)
        let window = try XCTUnwrap(screen.view.window)
        let picture = UIGraphicsImageRenderer(bounds: window.bounds).image { _ in window.drawHierarchy(in: window.bounds, afterScreenUpdates: true) }
        let attachment = XCTAttachment(image: picture)
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
        // Путь в каталоге самого приложения: оттуда снимки забирает сценарий сборки.
        let folder = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("shots")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        try picture.pngData()?.write(to: folder.appendingPathComponent("\(name).png"))
    }
}
