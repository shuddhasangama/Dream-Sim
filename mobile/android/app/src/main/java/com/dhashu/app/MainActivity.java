package com.dhashu.app;

import android.os.SystemClock;
import android.view.ViewGroup;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebView;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.WebViewListener;

public class MainActivity extends BridgeActivity {
    // Signup native-crash fix (OnePlus 8 Pro / Android 11): when the WebView's page process dies, Capacitor
    // leaves onRenderProcessGone unhandled and Android closes the whole app ("app has a bug"). Restart the
    // screen instead. At most once per 30 s, so a page that dies on every load still ends in a real report.
    private static long lastRecovery = -60000;

    @Override public void onCreate(android.os.Bundle state) {
        registerPlugin(SessionVault.class);
        registerPlugin(AppSettings.class);   // e2e-flow 10: open this app's Settings page
        registerPlugin(ConsentTab.class);    // DigiLocker: loads the page again by itself if the first load fails
        registerPlugin(PushGuard.class);     // push: register() only once Firebase is ready (never a crash)
        // Push crash fix: make sure the default FirebaseApp exists before any plugin can touch FirebaseMessaging.
        // FirebaseInitProvider normally does this; this is the explicit fallback. Never throws.
        PushGuard.ensureFirebase(getApplicationContext());
        // Fix 4: if the last run died while starting push, automatic push registration pauses (crash-loop breaker).
        PushGuard.checkLastRun(getApplicationContext());
        super.onCreate(state);
        getWindow().setFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE,
            android.view.WindowManager.LayoutParams.FLAG_SECURE);
        if (bridge != null) bridge.addWebViewListener(new WebViewListener() {
            @Override public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                long now = SystemClock.elapsedRealtime();
                if (now - lastRecovery < 30000) return false;
                lastRecovery = now;
                try {
                    if (view.getParent() instanceof ViewGroup) ((ViewGroup) view.getParent()).removeView(view);
                    view.destroy();   // a WebView whose page process died must not be used again
                } catch (Exception ignored) { /* already gone */ }
                recreate();           // a fresh WebView; the saved sign-in is in SessionVault
                return true;
            }
        });
    }
}
