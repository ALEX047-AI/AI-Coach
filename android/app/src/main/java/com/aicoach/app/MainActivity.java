package com.aicoach.app;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;
import android.widget.Toast;
import android.window.OnBackInvokedDispatcher;
import androidx.webkit.WebViewAssetLoader;
import java.io.IOException;
import java.io.OutputStream;

/**
 * Окно с веб-версией AI-Coach. Страница и модели лежат внутри APK и открываются по адресу https,
 * поэтому камера доступна как на обычном защищённом сайте, а сеть не нужна.
 */
public final class MainActivity extends Activity {
    private static final String TAG = "AiCoach";
    private static final String ORIGIN = "https://" + WebViewAssetLoader.DEFAULT_DOMAIN;
    private static final String HOME = ORIGIN + "/assets/web/index.html";
    /** Сборка веб-версии использует ES2022. */
    private static final int MIN_WEBVIEW = 94;
    private static final int ASK_CAMERA = 1;
    private static final int PICK_FILE = 2;
    private static final int SAVE_FILE = 3;
    private static final int MAX_CRASHES = 3;

    private static int crashes;

    private WebView web;
    private Host host;
    private PermissionRequest cameraRequest;
    private ValueCallback<Uri[]> fileCallback;
    private byte[] fileToSave;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(getColor(R.color.background));
        root.setOnApplyWindowInsetsListener(MainActivity::avoidBars);
        setContentView(root);
        // Повторный сбой WebView не должен превращаться в бесконечный перезапуск.
        if (webViewVersion() < MIN_WEBVIEW || crashes >= MAX_CRASHES) {
            root.addView(message());
            return;
        }
        host = new Host(this);
        web = createWebView();
        root.addView(web, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::goBack);
        }
        if (state == null || web.restoreState(state) == null) web.loadUrl(HOME);
    }

    @SuppressLint("SetJavaScriptEnabled") // открываются только файлы самого приложения
    private WebView createWebView() {
        WebView view = new WebView(this);
        view.setBackgroundColor(Color.TRANSPARENT);
        WebSettings settings = view.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(true); // выбранное пользователем видео приходит как content://
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setTextZoom(Math.round(100 * getResources().getConfiguration().fontScale));
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG);
        view.addJavascriptInterface(host, "AiCoachHost");

        WebViewAssetLoader files =
                new WebViewAssetLoader.Builder().addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this)).build();
        view.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest request) {
                return files.shouldInterceptRequest(request.getUrl());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest request) {
                return !isOwn(request.getUrl());
            }

            @Override
            public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail detail) {
                Log.e(TAG, "WebView остановлен, сбой: " + detail.didCrash());
                crashes++;
                recreate(); // без этого Android закрыл бы приложение
                return true;
            }
        });
        view.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(PermissionRequest request) {
                allowCamera(request);
            }

            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> callback, FileChooserParams params) {
                return pickFile(callback, params);
            }
        });
        return view;
    }

    private static boolean isOwn(Uri uri) {
        return uri != null && ORIGIN.equals(uri.getScheme() + "://" + uri.getAuthority());
    }

    /** Страница получает только камеру и только после согласия пользователя в системном окне. */
    private void allowCamera(PermissionRequest request) {
        String[] wanted = request.getResources();
        if (!isOwn(request.getOrigin()) || wanted.length != 1 || !PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(wanted[0])) {
            request.deny();
        } else if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            request.grant(wanted);
        } else {
            if (cameraRequest != null) cameraRequest.deny();
            cameraRequest = request;
            requestPermissions(new String[] {Manifest.permission.CAMERA}, ASK_CAMERA);
        }
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code != ASK_CAMERA || cameraRequest == null) return;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) cameraRequest.grant(cameraRequest.getResources());
        else cameraRequest.deny();
        cameraRequest = null;
    }

    private boolean pickFile(ValueCallback<Uri[]> callback, WebChromeClient.FileChooserParams params) {
        if (fileCallback != null) fileCallback.onReceiveValue(null);
        fileCallback = callback;
        String[] types = params.getAcceptTypes();
        boolean video = types.length > 0 && types[0].startsWith("video");
        // Копия с другого устройства может прийти с любым типом, её содержимое проверяет страница.
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(video ? "video/*" : "*/*");
        if (open(intent, PICK_FILE)) return true;
        fileCallback = null;
        return false;
    }

    void askWhereToSave(String name, byte[] data, String type) {
        fileToSave = data;
        Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT)
                .addCategory(Intent.CATEGORY_OPENABLE).setType(type).putExtra(Intent.EXTRA_TITLE, name);
        if (!open(intent, SAVE_FILE)) fileToSave = null;
    }

    private boolean open(Intent intent, int code) {
        try {
            startActivityForResult(intent, code);
            return true;
        } catch (ActivityNotFoundException e) {
            Log.e(TAG, "Нет приложения для работы с файлами", e);
            return false;
        }
    }

    @Override
    protected void onActivityResult(int code, int result, Intent data) {
        super.onActivityResult(code, result, data);
        Uri uri = result == RESULT_OK && data != null ? data.getData() : null;
        if (code == PICK_FILE && fileCallback != null) {
            fileCallback.onReceiveValue(uri == null ? null : new Uri[] {uri});
            fileCallback = null;
        } else if (code == SAVE_FILE) {
            boolean saved = fileToSave != null && uri != null && write(uri, fileToSave);
            fileToSave = null;
            if (uri != null) Toast.makeText(this, saved ? R.string.saved : R.string.not_saved, Toast.LENGTH_LONG).show();
        }
    }

    private boolean write(Uri uri, byte[] data) {
        try (OutputStream out = getContentResolver().openOutputStream(uri, "wt")) {
            if (out == null) return false;
            out.write(data);
            return true;
        } catch (IOException | SecurityException e) {
            Log.e(TAG, "Файл не записан", e);
            return false;
        }
    }

    private void goBack() {
        if (web != null && web.canGoBack()) web.goBack();
        else finish();
    }

    @Override
    @SuppressLint("GestureBackNavigation") // с Android 13 работает обратный вызов из onCreate
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        goBack();
    }

    @Override
    protected void onPause() {
        if (web != null) web.onPause();
        super.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) web.onResume();
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        if (web != null) web.saveState(out);
    }

    @Override
    protected void onDestroy() {
        if (host != null) host.close();
        if (web != null) {
            ((ViewGroup) web.getParent()).removeView(web);
            web.destroy();
        }
        super.onDestroy();
    }

    /** Содержимое не заходит под системные панели, вырез и клавиатуру. */
    private static WindowInsets avoidBars(View view, WindowInsets insets) {
        if (Build.VERSION.SDK_INT >= 30) {
            Insets i = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
            view.setPadding(i.left, i.top, i.right, i.bottom);
            return WindowInsets.CONSUMED;
        }
        return view.onApplyWindowInsets(insets);
    }

    private static int webViewVersion() {
        PackageInfo info = WebView.getCurrentWebViewPackage();
        if (info == null || info.versionName == null) return 0;
        try {
            return Integer.parseInt(info.versionName.split("\\.")[0]);
        } catch (NumberFormatException e) {
            return MIN_WEBVIEW; // нестандартная сборка: пусть попробует
        }
    }

    private TextView message() {
        TextView text = new TextView(this);
        text.setText(R.string.old_webview);
        text.setTextColor(Color.WHITE);
        text.setTextSize(18);
        text.setGravity(Gravity.CENTER);
        text.setPadding(64, 64, 64, 64);
        return text;
    }
}
