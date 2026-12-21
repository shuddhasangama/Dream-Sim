package com.dhashu.app;

import android.util.Log;
import androidx.annotation.NonNull;
import com.capacitorjs.plugins.pushnotifications.MessagingService;
import com.capacitorjs.plugins.pushnotifications.PushNotificationsPlugin;
import com.google.firebase.messaging.RemoteMessage;

// Fix 4 (crash loop with notifications on): the Capacitor plugin's messaging service shows a foreground
// notification and hands the message to the page with no guard, on Firebase's own thread, so any error there
// closed the whole app (and a message kept for "later" was replayed, unguarded, on the next start). This
// service replaces it in AndroidManifest.xml: every call is wrapped, and a message that arrives while the app
// is not open is NOT kept for a replay at start (Android already shows notification messages by itself then).
public class SafeMessagingService extends MessagingService {
    private static final String TAG = "DhaShuPush";

    @Override
    public void onMessageReceived(@NonNull RemoteMessage remoteMessage) {
        try {
            if (PushNotificationsPlugin.getPushNotificationsInstance() == null) return;
            super.onMessageReceived(remoteMessage);
        } catch (Throwable error) {
            Log.w(TAG, "A push message could not be shown in the app.", error);
        }
    }

    @Override
    public void onNewToken(@NonNull String token) {
        try {
            super.onNewToken(token);
        } catch (Throwable error) {
            Log.w(TAG, "A new push token could not be passed on.", error);
        }
    }
}
