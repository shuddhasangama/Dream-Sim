package com.dhashu.app;

import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.google.firebase.FirebaseApp;
import com.google.firebase.messaging.FirebaseMessaging;
import java.util.concurrent.atomic.AtomicBoolean;

// Push crash fix (Dec 2026): Capacitor's PushNotifications.register() calls FirebaseMessaging.getInstance(),
// which throws IllegalStateException ("Default FirebaseApp is not initialized") when the build has no
// Firebase config. Capacitor re-throws plugin exceptions on its plugin thread, so that closes the whole app
// and no JavaScript try/catch can stop it. The app asks this plugin first (src/push.js) and calls register()
// only when the default FirebaseApp exists. ensureFirebase() never throws.
//
// Fix 4 (crash loop with notifications on): every Firebase call the app makes now goes through this plugin and
// is wrapped (register() below replaces the Capacitor plugin's register()), the notification channel is created
// here, and SafeMessagingService wraps the messaging service. As a last line of defence, a crash-loop breaker:
// a marker is written (synchronously) before the Firebase calls and cleared once they finish. If the process
// dies in between, the next start finds the marker and reports blocked: automatic registration stops until the
// member turns notifications on again in Settings (reset()), so the app can never crash on every open.
@CapacitorPlugin(name = "PushGuard")
public class PushGuard extends Plugin {
    private static final String TAG = "DhaShuPush";
    private static final String PREFS = "dhashu_push_guard";
    private static final String INFLIGHT = "inflight_at";
    private static final String BLOCKED = "blocked";
    private static final String CHANNEL_ID = "dhashu_updates";
    private static final long SETTLE_MS = 20000;   // alive this long after starting: the start did not crash

    // True when the default FirebaseApp exists (initialising it from google-services.json resources if needed).
    static boolean ensureFirebase(Context context) {
        if (context == null) return false;
        try {
            if (FirebaseApp.getApps(context).isEmpty()) {
                // Returns null (no throw) when the build has no google_app_id resource: no google-services.json.
                if (FirebaseApp.initializeApp(context) == null) {
                    Log.w(TAG, "Firebase is not configured in this build; push notifications are unavailable.");
                    return false;
                }
            }
            FirebaseApp.getInstance();   // the DEFAULT app specifically (register() needs this one)
            return true;
        } catch (Throwable error) {
            Log.w(TAG, "Firebase could not start; push notifications are unavailable.", error);
            return false;
        }
    }

    private static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    // Called once at app start (MainActivity): a marker left by the previous run means it died while starting push.
    private static boolean lastRunChecked = false;   // once per process: a recreate() must not read this run's own marker

    static synchronized void checkLastRun(Context context) {
        if (context == null || lastRunChecked) return;
        lastRunChecked = true;
        try {
            SharedPreferences p = prefs(context);
            if (p.getLong(INFLIGHT, 0) > 0) {
                Log.w(TAG, "The last push start did not finish; automatic push registration is paused until Settings.");
                p.edit().remove(INFLIGHT).putBoolean(BLOCKED, true).commit();
            }
        } catch (Throwable ignored) { /* never blocks the app */ }
    }

    private static boolean blocked(Context context) {
        try { return prefs(context).getBoolean(BLOCKED, false); } catch (Throwable e) { return false; }
    }

    private static void mark(Context context, boolean starting) {
        try {
            SharedPreferences.Editor e = prefs(context).edit();
            if (starting) e.putLong(INFLIGHT, System.currentTimeMillis()); else e.remove(INFLIGHT);
            e.commit();   // synchronous: the marker must be on disk before a crash
        } catch (Throwable ignored) { /* never blocks the app */ }
    }

    private static void createChannel(Context context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O || context == null) return;
        try {
            NotificationManager manager = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
            if (manager == null || manager.getNotificationChannel(CHANNEL_ID) != null) return;
            NotificationChannel channel = new NotificationChannel(CHANNEL_ID, "DhaShu updates", NotificationManager.IMPORTANCE_HIGH);
            channel.setLockscreenVisibility(android.app.Notification.VISIBILITY_PRIVATE);
            manager.createNotificationChannel(channel);
        } catch (Throwable error) {
            Log.w(TAG, "Notification channel could not be created.", error);
        }
    }

    @PluginMethod
    public void status(PluginCall call) {
        JSObject result = new JSObject();
        try {
            boolean blocked = blocked(getContext());
            boolean ready = !blocked && ensureFirebase(getContext());
            result.put("ready", ready);
            result.put("blocked", blocked);
            result.put("reason", blocked ? "stopped_after_crash" : ready ? "ok" : "firebase_not_configured");
        } catch (Throwable error) {
            result.put("ready", false);
            result.put("reason", "error");
        }
        call.resolve(result);
    }

    // Settings › Turn on notifications: the member asks again, so the breaker is cleared.
    @PluginMethod
    public void reset(PluginCall call) {
        try { prefs(getContext()).edit().remove(BLOCKED).remove(INFLIGHT).commit(); } catch (Throwable ignored) { /* nothing to clear */ }
        call.resolve();
    }

    // The FCM token, without the Capacitor plugin's unguarded register(). Resolves {token} or {error}; never
    // rejects and never throws. The plugin's 'registration' listener still receives rotated tokens.
    @PluginMethod
    public void register(PluginCall call) {
        final Context context = getContext();
        final AtomicBoolean answered = new AtomicBoolean(false);
        final Handler main = new Handler(Looper.getMainLooper());
        final Runnable settle = () -> mark(context, false);
        try {
            if (blocked(context) || !ensureFirebase(context)) {
                JSObject out = new JSObject();
                out.put("error", blocked(context) ? "stopped_after_crash" : "firebase_not_configured");
                call.resolve(out);
                return;
            }
            mark(context, true);
            main.postDelayed(settle, SETTLE_MS);   // still alive: whatever happens next, this start did not crash
            createChannel(context);
            FirebaseMessaging messaging = FirebaseMessaging.getInstance();
            messaging.setAutoInitEnabled(true);
            messaging.getToken().addOnCompleteListener(task -> {
                try {
                    if (!answered.compareAndSet(false, true)) return;
                    JSObject out = new JSObject();
                    if (task.isSuccessful() && task.getResult() != null) out.put("token", task.getResult());
                    else out.put("error", "token_unavailable");
                    call.resolve(out);
                } catch (Throwable error) {
                    Log.w(TAG, "Push token could not be read.", error);
                } finally {
                    main.removeCallbacks(settle);
                    mark(context, false);
                }
            });
        } catch (Throwable error) {
            Log.w(TAG, "Push registration failed; notifications are unavailable.", error);
            main.removeCallbacks(settle);
            mark(context, false);
            if (answered.compareAndSet(false, true)) {
                JSObject out = new JSObject();
                out.put("error", "register_failed");
                call.resolve(out);
            }
        }
    }
}
