package com.dhashu.app;

import android.content.Context;
import android.util.Log;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.google.firebase.FirebaseApp;

// Push crash fix (Dec 2026): Capacitor's PushNotifications.register() calls FirebaseMessaging.getInstance(),
// which throws IllegalStateException ("Default FirebaseApp is not initialized") when the build has no
// Firebase config. Capacitor re-throws plugin exceptions on its plugin thread, so that closes the whole app
// and no JavaScript try/catch can stop it. The app asks this plugin first (src/push.js) and calls register()
// only when the default FirebaseApp exists. ensureFirebase() never throws.
@CapacitorPlugin(name = "PushGuard")
public class PushGuard extends Plugin {
    private static final String TAG = "DhaShuPush";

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

    @PluginMethod
    public void status(PluginCall call) {
        boolean ready = ensureFirebase(getContext());
        JSObject result = new JSObject();
        result.put("ready", ready);
        result.put("reason", ready ? "ok" : "firebase_not_configured");
        call.resolve(result);
    }
}
