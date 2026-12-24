import UniformTypeIdentifiers
import WebKit

/// Отдаёт странице файлы из самого приложения по адресу aicoach://app/. Сеть при этом не используется.
final class AppFiles: NSObject, WKURLSchemeHandler {
    static let scheme = "aicoach"
    static let host = "app"
    static let home = URL(string: "\(scheme)://\(host)/index.html")!

    private let root: URL
    /// Обращаться только из главного потока: WebKit запрещает отвечать на остановленный запрос.
    private var active = Set<ObjectIdentifier>()

    init(root: URL) {
        self.root = root.standardizedFileURL
    }

    /// Файл внутри каталога приложения или nil, если адрес ведёт за его пределы.
    func file(for url: URL) -> URL? {
        guard url.scheme == Self.scheme, url.host == Self.host else { return nil }
        let path = url.path.isEmpty || url.path == "/" ? "/index.html" : url.path
        let file = root.appendingPathComponent(path).standardizedFileURL
        return file.path.hasPrefix(root.path + "/") ? file : nil
    }

    /// Модуль JavaScript и WebAssembly браузер запускает только с правильным типом.
    static func type(of file: URL) -> String {
        switch file.pathExtension.lowercased() {
        case "js", "mjs": "text/javascript"
        case "wasm": "application/wasm"
        case "webmanifest": "application/manifest+json"
        case "task": "application/octet-stream"
        default: UTType(filenameExtension: file.pathExtension)?.preferredMIMEType ?? "application/octet-stream"
        }
    }

    func webView(_ webView: WKWebView, start task: any WKURLSchemeTask) {
        let id = ObjectIdentifier(task)
        active.insert(id)
        guard let url = task.request.url, let file = file(for: url) else {
            finish(task, id, nil, URL(string: "about:blank")!)
            return
        }
        // Модель занимает мегабайты, поэтому читается не в главном потоке.
        DispatchQueue.global(qos: .userInitiated).async {
            let data = try? Data(contentsOf: file, options: .mappedIfSafe)
            DispatchQueue.main.async { self.finish(task, id, data, url) }
        }
    }

    func webView(_ webView: WKWebView, stop task: any WKURLSchemeTask) {
        active.remove(ObjectIdentifier(task))
    }

    private func finish(_ task: any WKURLSchemeTask, _ id: ObjectIdentifier, _ data: Data?, _ url: URL) {
        guard active.remove(id) != nil else { return }
        let headers = [
            "Content-Type": Self.type(of: url),
            "Content-Length": String(data?.count ?? 0),
            "X-Content-Type-Options": "nosniff",
        ]
        let response = HTTPURLResponse(url: url, statusCode: data == nil ? 404 : 200, httpVersion: "HTTP/1.1", headerFields: headers)!
        task.didReceive(response)
        if let data { task.didReceive(data) }
        task.didFinish()
    }
}
