package com.dhashu.app;

import android.content.ActivityNotFoundException;
import android.content.ComponentName;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.annotation.NonNull;
import androidx.browser.customtabs.CustomTabsCallback;
import androidx.browser.customtabs.CustomTabsClient;
import androidx.browser.customtabs.CustomTabsIntent;
import androidx.browser.customtabs.CustomTabsServiceConnection;
import androidx.browser.customtabs.CustomTabsSession;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/**
 * Opens the DigiLocker consent page in a Custom Tab, like @capacitor/browser, with two differences: it waits for
 * the browser to be ready first, and when the browser reports that the FIRST page could not load it loads the same
 * link again by itself (twice at most). Nothing is ever reloaded after a page has loaded, so a member who is
 * typing an Aadhaar number or OTP is never interrupted. The link is not stored or logged.
 */
@CapacitorPlugin(name = "ConsentTab")
public class ConsentTab extends Plugin {
    private static final long[] RETRY_AFTER_MS = {500, 1500};
    private static final long READY_WAIT_MS = 2000;   // then open anyway, without automatic retry

    private final Handler main = new Handler(Looper.getMainLooper());
    private ActivityResultLauncher<Intent> launcher;
    private CustomTabsServiceConnection connection;
    private CustomTabsSession session;
    private Uri url;
    private int retries;
    private boolean open, loaded;
    private final Runnable retry = this::loadAgain;

    @Override public void load() {
        launcher = bridge.registerForActivityResult(new ActivityResultContracts.StartActivityForResult(), result -> finished());
    }

    @PluginMethod public void open(PluginCall call) {
        String link = call.getString("url");
        Uri next = link == null ? null : Uri.parse(link);
        if (next == null || !"https".equals(next.getScheme())) { call.reject("A valid link is required."); return; }
        main.post(() -> {
            reset();
            url = next;
            Runnable late = () -> launch(call);
            String browser = CustomTabsClient.getPackageName(getContext(), null);
            if (browser == null) { launch(call); return; }
            connection = new CustomTabsServiceConnection() {
                @Override public void onCustomTabsServiceConnected(@NonNull ComponentName name, @NonNull CustomTabsClient client) {
                    if (connection != this || open) return;   // too late: already opened without it
                    main.removeCallbacks(late);
                    client.warmup(0);
                    session = client.newSession(new Events());
                    launch(call);
                }
                @Override public void onServiceDisconnected(ComponentName name) {}
            };
            main.postDelayed(late, READY_WAIT_MS);
            if (!CustomTabsClient.bindCustomTabsService(getContext(), browser, connection)) {
                connection = null;
                main.removeCallbacks(late);
                launch(call);
            }
        });
    }

    private Intent intent() {
        Intent intent = new CustomTabsIntent.Builder(session).setShareState(CustomTabsIntent.SHARE_STATE_ON).build().intent;
        intent.setData(url);
        return intent;
    }

    private void launch(PluginCall call) {
        try {
            open = true;
            launcher.launch(intent());
            call.resolve();
        } catch (ActivityNotFoundException e) {
            reset();
            call.reject("The browser could not be opened.");
        }
    }

    // The same session: the browser loads the link in the tab that is already open.
    private void loadAgain() {
        if (!open || loaded || getActivity() == null) return;
        try {
            getActivity().startActivity(intent().addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP));
        } catch (RuntimeException e) { /* the browser's own error page and its reload button stay */ }
    }

    private class Events extends CustomTabsCallback {
        @Override public void onNavigationEvent(int event, Bundle extras) {
            if (!open || loaded) return;
            if (event == NAVIGATION_STARTED) main.removeCallbacks(retry);   // the member reloaded it first
            else if (event == NAVIGATION_FINISHED) { loaded = true; main.removeCallbacks(retry); }
            else if (event == NAVIGATION_FAILED && retries < RETRY_AFTER_MS.length) {
                main.removeCallbacks(retry);
                main.postDelayed(retry, RETRY_AFTER_MS[retries++]);
            }
        }
        // As in @capacitor/browser: before Android 14 closing a minimised tab is not always reported.
        @Override public void onMinimized(@NonNull Bundle extras) {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.UPSIDE_DOWN_CAKE) finished();
        }
    }

    private void finished() {
        if (!open) return;   // once for each open()
        reset();
        notifyListeners("browserFinished", null);
    }

    private void reset() {
        main.removeCallbacks(retry);
        open = loaded = false;
        retries = 0;
        session = null;
        url = null;
        if (connection != null) {
            try { getContext().unbindService(connection); } catch (IllegalArgumentException e) { /* not bound */ }
            connection = null;
        }
    }

    @Override protected void handleOnResume() { main.removeCallbacks(retry); }   // back in DhaShu: never open over it
    @Override protected void handleOnDestroy() { reset(); }
}
