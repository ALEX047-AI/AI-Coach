import UIKit
import WebKit

/// Окно с веб-версией AI-Coach. Страница и модели лежат внутри приложения.
final class WebViewController: UIViewController, WKNavigationDelegate, WKUIDelegate {
    private static let maxCrashes = 3

    private(set) var web: WKWebView!
    private var crashes = 0

    override func viewDidLoad() {
        super.viewDidLoad()
        let background = UIColor(named: "Background") ?? .black
        view.backgroundColor = background

        let configuration = WKWebViewConfiguration()
        let root = Bundle.main.resourceURL!.appendingPathComponent("dist", isDirectory: true)
        configuration.setURLSchemeHandler(AppFiles(root: root), forURLScheme: AppFiles.scheme)
        configuration.allowsInlineMediaPlayback = true
        configuration.mediaTypesRequiringUserActionForPlayback = []
        configuration.userContentController.add(Host(screen: self), name: Host.name)
        configuration.userContentController.addUserScript(
            WKUserScript(source: Host.script, injectionTime: .atDocumentStart, forMainFrameOnly: true))

        web = WKWebView(frame: .zero, configuration: configuration)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.isOpaque = false
        web.backgroundColor = background
        web.scrollView.contentInsetAdjustmentBehavior = .never // отступы от выреза делает сама страница
        web.allowsBackForwardNavigationGestures = true
        #if DEBUG
            web.isInspectable = true
        #endif
        web.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(web)
        NSLayoutConstraint.activate([
            web.topAnchor.constraint(equalTo: view.topAnchor),
            web.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            web.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            web.trailingAnchor.constraint(equalTo: view.trailingAnchor),
        ])
        web.load(URLRequest(url: AppFiles.home))
    }

    /// Приложение открывает только свои страницы.
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction) async -> WKNavigationActionPolicy {
        guard let url = action.request.url else { return .cancel }
        return url.scheme == AppFiles.scheme && url.host == AppFiles.host ? .allow : .cancel
    }

    /// Страница получает только камеру. Согласие пользователя iOS спрашивает сама.
    func webView(
        _ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin,
        initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType,
        decisionHandler: @escaping @MainActor (WKPermissionDecision) -> Void
    ) {
        let own = origin.protocol == AppFiles.scheme && origin.host == AppFiles.host
        decisionHandler(own && type == .camera ? .grant : .deny)
    }

    /// Повторный сбой не должен превращаться в бесконечный перезапуск.
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        crashes += 1
        if crashes < Self.maxCrashes { webView.load(URLRequest(url: AppFiles.home)) }
    }
}
