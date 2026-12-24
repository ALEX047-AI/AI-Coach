package com.aicoach.app;

import android.speech.tts.TextToSpeech;
import android.util.Base64;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import java.nio.charset.StandardCharsets;
import java.util.Locale;

/** То, чего нет в WebView: голос, сохранение файла, негаснущий экран. Доступно странице как AiCoachHost. */
final class Host {
    private final MainActivity activity;
    private TextToSpeech speech;
    private volatile boolean ready;

    Host(MainActivity activity) {
        this.activity = activity;
        speech = new TextToSpeech(activity, status -> ready = status == TextToSpeech.SUCCESS);
    }

    @JavascriptInterface
    public boolean canSpeak() {
        return ready;
    }

    @JavascriptInterface
    public void speak(String text, String language) {
        TextToSpeech engine = speech;
        if (engine == null || !ready) return;
        engine.setLanguage(Locale.forLanguageTag(language));
        engine.setSpeechRate(1.1f);
        engine.speak(text, TextToSpeech.QUEUE_FLUSH, null, "tip"); // опоздавшая фраза хуже пропущенной
    }

    @JavascriptInterface
    public void saveFile(String name, String data, String type) {
        byte[] bytes = type.startsWith("image/") ? Base64.decode(data, Base64.DEFAULT) : data.getBytes(StandardCharsets.UTF_8);
        activity.runOnUiThread(() -> activity.askWhereToSave(name, bytes, type));
    }

    @JavascriptInterface
    public void keepAwake(boolean on) {
        activity.runOnUiThread(() -> {
            if (on) activity.getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            else activity.getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        });
    }

    void close() {
        if (speech != null) speech.shutdown();
        speech = null;
        ready = false;
    }
}
