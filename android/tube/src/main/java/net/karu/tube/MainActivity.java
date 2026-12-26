package net.karu.tube;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;

/**
 * Karu-tube for Android: the Karu-tube page (server/karutube.*, served by tube.py at /tube/) in a WebView, plus what a
 * page can't do on a phone:
 *  - full-screen video (YouTube's own button): the video fills the screen and turns sideways; back leaves it;
 *  - the back button goes back in the page (a sheet, the player, a channel, another tab) before leaving the app;
 *  - Share -> Karu-tube, or a YouTube link opened with the app (Open by default), plays that video here (or opens that channel);
 *  - the file picker, for the Google Takeout import;
 *  - the screen stays on while a video plays; leaving the app pauses it, unless "Play in the background" is on (You →
 *    Settings, kept here, for this phone): then the sound goes on (PlaybackService: a notification with Pause / Play);
 *  - links that aren't Karu-tube's open outside (the YouTube app, the browser), and so does the Download of a new version.
 * Sign-in is the page's own: a 6-digit code from Karu-tube's You tab ("Connect a phone") gives this app a key for
 * Karu-tube only, kept in the WebView's storage. The server is on the tailnet: Tailscale must be on.
 */
public class MainActivity extends Activity {
    static final String SITE = BuildConfig.KARU_URL;
    static final String HOME = SITE + "/tube/";
    private static final int FILES = 7;

    private final Handler main = new Handler(Looper.getMainLooper());
    private FrameLayout root;
    private WebView web;
    private View offline;
    private View full;                                       // YouTube's full-screen view, while shown
    private WebChromeClient.CustomViewCallback fullDone;
    private ValueCallback<Uri[]> picking;                    // the page's file input, waiting for a file
    private String pendingShare;                             // a shared link, until the page is loaded
    private boolean loaded;
    static volatile MainActivity current;                    // for the notification's Pause / Play
    private volatile boolean playingNow, inFront;
    private static final long STOP_MS = 10 * 60 * 1000;      // behind, nothing playing: the notification goes after this
    private final Runnable stopIfIdle = () -> { if (!playingNow && !inFront) PlaybackService.hide(this); };

    boolean background() { return getSharedPreferences("kt", MODE_PRIVATE).getBoolean("background", false); }

    /** The page stays "on screen" for its video player while it plays in the background (else it would pause). */
    private final class KeepWeb extends WebView {
        KeepWeb() { super(MainActivity.this); }
        @Override protected void onWindowVisibilityChanged(int v) {
            super.onWindowVisibilityChanged(v != View.VISIBLE && background() && playingNow ? View.VISIBLE : v);
        }
    }

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().setStatusBarColor(Color.TRANSPARENT);
        getWindow().setNavigationBarColor(Color.TRANSPARENT);
        getWindow().setDecorFitsSystemWindows(false);
        root = new FrameLayout(this);
        root.setBackgroundColor(0xFF0A080C);
        root.setOnApplyWindowInsetsListener((v, i) -> {   // the page sits clear of the status and navigation bars
            android.graphics.Insets s = i.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
            android.graphics.Insets k = i.getInsets(WindowInsets.Type.ime());
            v.setPadding(s.left, s.top, s.right, Math.max(s.bottom, k.bottom));
            return WindowInsets.CONSUMED;
        });
        setContentView(root);

        current = this;
        web = new KeepWeb();
        web.setBackgroundColor(0xFF0A080C);
        WebSettings ws = web.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setMediaPlaybackRequiresUserGesture(false);   // a tapped video starts at once (the tap was in the page)
        ws.setSupportMultipleWindows(false);             // target=_blank comes to shouldOverrideUrlLoading below
        ws.setUserAgentString(ws.getUserAgentString() + " KaruTube/" + versionName());
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, true);   // YouTube's player keeps its own settings
        web.addJavascriptInterface(new Bridge(), "KaruTubeApp");
        web.setWebViewClient(new Client());
        web.setWebChromeClient(new Chrome());
        root.addView(web, new FrameLayout.LayoutParams(-1, -1));
        root.addView(offline = offlineView(), new FrameLayout.LayoutParams(-1, -1));
        offline.setVisibility(View.GONE);

        if (b != null) web.restoreState(b);
        else web.loadUrl(HOME + "?app=1");
        take(getIntent());
        whenOnline();
    }

    @Override protected void onSaveInstanceState(Bundle out) { super.onSaveInstanceState(out); web.saveState(out); }

    @Override protected void onNewIntent(Intent i) { super.onNewIntent(i); setIntent(i); take(i); }

    /** A link shared to the app, or a YouTube link opened with it: to the page now, or once it's loaded. */
    private void take(Intent i) {
        if (i == null) return;
        String text;
        if (Intent.ACTION_SEND.equals(i.getAction())) text = i.getStringExtra(Intent.EXTRA_TEXT);
        else if (Intent.ACTION_VIEW.equals(i.getAction()) && i.getData() != null) text = i.getData().toString();
        else return;
        if (text == null || text.trim().isEmpty()) return;
        i.setAction(Intent.ACTION_MAIN);   // (not again after turning the phone)
        pendingShare = text;
        if (loaded) deliver();
    }
    private void deliver() {
        if (pendingShare == null) return;
        String js = "window.KT_OPEN&&KT_OPEN(" + JSONObject.quote(pendingShare) + ")";
        pendingShare = null;
        main.postDelayed(() -> web.evaluateJavascript(js, null), 400);
    }

    @Override public void onBackPressed() {
        if (full != null) { leaveFull(); return; }
        if (offline.getVisibility() == View.VISIBLE) { super.onBackPressed(); return; }
        web.evaluateJavascript("window.KT_BACK?KT_BACK():false", r -> { if (!"true".equals(r)) super.onBackPressed(); });
    }

    @Override protected void onPause() {
        inFront = false;
        if (!(background() && playingNow)) {   // (Play in the background: the video goes on, the notification says so)
            web.evaluateJavascript("window.KT_PAUSE&&KT_PAUSE()", null);
            web.onPause();
        }
        super.onPause();
    }
    @Override protected void onResume() {
        super.onResume(); inFront = true; web.onResume();
        main.removeCallbacks(stopIfIdle);
        if (!playingNow) PlaybackService.hide(this);
    }

    void toggleFromNotification() { main.post(() -> web.evaluateJavascript("window.KT_TOGGLE&&KT_TOGGLE()", null)); }

    @Override protected void onDestroy() {
        if (current == this) current = null;
        PlaybackService.hide(this);
        if (netWatch != null) try { getSystemService(ConnectivityManager.class).unregisterNetworkCallback(netWatch); } catch (Exception ignored) {}
        web.destroy();
        super.onDestroy();
    }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        if (code == FILES && picking != null) {
            picking.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            picking = null;
            return;
        }
        super.onActivityResult(code, result, data);
    }

    // ------------------------------------------------------------ the page and links
    private final class Client extends WebViewClient {
        @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
            if (!r.isForMainFrame()) return false;
            Uri u = r.getUrl();
            if (SITE.equals(u.getScheme() + "://" + u.getAuthority()) && u.getPath() != null && u.getPath().startsWith("/tube")
                    && !u.getPath().endsWith(".apk")) return false;
            outside(u);   // YouTube, Takeout, a new version's download: the phone's own apps
            return true;
        }
        @Override public void onPageFinished(WebView v, String url) {
            if (url != null && url.startsWith(HOME)) { loaded = true; deliver(); }
        }
        @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
            if (r.isForMainFrame()) { loaded = false; offline.setVisibility(View.VISIBLE); }
        }
    }

    private void outside(Uri u) {
        String s = u.getScheme();
        if (!"https".equals(s) && !"http".equals(s)) return;
        Intent i = new Intent(Intent.ACTION_VIEW, u).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        // YouTube links are this app's own (Open by default): the page's "YouTube" button means the browser, not here again
        if (isYouTube(u)) i.setSelector(Intent.makeMainSelectorActivity(Intent.ACTION_MAIN, Intent.CATEGORY_APP_BROWSER));
        try { startActivity(i); }
        catch (ActivityNotFoundException ignored) {}
    }
    static boolean isYouTube(Uri u) {
        String h = u.getHost() == null ? "" : u.getHost().toLowerCase(java.util.Locale.ROOT);
        return h.equals("youtu.be") || h.equals("youtube.com") || h.endsWith(".youtube.com");
    }

    // ------------------------------------------------------------ full screen, files
    private final class Chrome extends WebChromeClient {
        @Override public void onShowCustomView(View v, CustomViewCallback done) {
            if (full != null) { done.onCustomViewHidden(); return; }
            full = v; fullDone = done;
            v.setBackgroundColor(Color.BLACK);
            ((ViewGroup) getWindow().getDecorView()).addView(v, new FrameLayout.LayoutParams(-1, -1));
            WindowInsetsController c = getWindow().getInsetsController();
            if (c != null) { c.hide(WindowInsets.Type.systemBars()); c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE); }
            setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
        }
        @Override public void onHideCustomView() { leaveFull(); }

        @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
            if (picking != null) picking.onReceiveValue(null);
            picking = cb;
            Intent i = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
                    .putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"application/zip", "application/x-zip-compressed", "text/csv", "text/comma-separated-values", "application/octet-stream"});
            try { startActivityForResult(Intent.createChooser(i, "Choose the Takeout file"), FILES); }
            catch (ActivityNotFoundException e) { picking = null; return false; }
            return true;
        }

        @Override public Bitmap getDefaultVideoPoster() { return Bitmap.createBitmap(1, 1, Bitmap.Config.ARGB_8888); }   // no grey play icon
    }

    private void leaveFull() {
        if (full == null) return;
        ((ViewGroup) getWindow().getDecorView()).removeView(full);
        full = null;
        WindowInsetsController c = getWindow().getInsetsController();
        if (c != null) c.show(WindowInsets.Type.systemBars());
        setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED);
        if (fullDone != null) { fullDone.onCustomViewHidden(); fullDone = null; }
    }

    // ------------------------------------------------------------ what the page may ask of the app
    private final class Bridge {
        @JavascriptInterface public long version() { return versionCode(); }
        @JavascriptInterface public String versionName() { return MainActivity.this.versionName(); }
        @JavascriptInterface public void playing(boolean on) {
            main.post(() -> {
                playingNow = on; PlaybackService.playing = on;
                if (on) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                if (!background()) return;
                main.removeCallbacks(stopIfIdle);
                if (on) { if (!PlaybackService.running) PlaybackService.show(MainActivity.this); else PlaybackService.update(MainActivity.this); }
                else if (inFront) PlaybackService.hide(MainActivity.this);
                else { PlaybackService.update(MainActivity.this); main.postDelayed(stopIfIdle, STOP_MS); }
            });
        }
        @JavascriptInterface public void track(String title, String channel) {
            PlaybackService.title = title == null ? "" : title; PlaybackService.channel = channel == null ? "" : channel;
            main.post(() -> PlaybackService.update(MainActivity.this));
        }
        @JavascriptInterface public boolean background() { return MainActivity.this.background(); }
        @JavascriptInterface public void setBackground(boolean on) {
            getSharedPreferences("kt", MODE_PRIVATE).edit().putBoolean("background", on).apply();
            main.post(() -> {
                if (on && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED)
                    requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS}, 8);   // (the Pause / Play notification)
                if (on && playingNow) PlaybackService.show(MainActivity.this);
                if (!on) PlaybackService.hide(MainActivity.this);
            });
        }
        @JavascriptInterface public void open(String url) {
            Uri u = Uri.parse(url == null ? "" : url);
            main.post(() -> outside(u));
        }
    }

    long versionCode() {
        try { return getPackageManager().getPackageInfo(getPackageName(), 0).getLongVersionCode(); } catch (Exception e) { return 0; }
    }
    String versionName() {
        try { return getPackageManager().getPackageInfo(getPackageName(), 0).versionName; } catch (Exception e) { return "?"; }
    }

    // ------------------------------------------------------------ no connection
    private View offlineView() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        box.setBackgroundColor(0xFF0A080C);
        int pad = dp(32);
        box.setPadding(pad, pad, pad, pad);
        TextView t = new TextView(this);
        t.setText("Karu-tube can't reach Karu");
        t.setTextColor(0xFFF6F4F7); t.setTextSize(22); t.setGravity(Gravity.CENTER);
        t.setTypeface(t.getTypeface(), android.graphics.Typeface.BOLD);
        TextView s = new TextView(this);
        s.setText("Karu-tube lives on Karu's server at home. Check that Tailscale is on, then try again.");
        s.setTextColor(0xFFAAA3B0); s.setTextSize(15); s.setGravity(Gravity.CENTER);
        s.setPadding(0, dp(10), 0, dp(24));
        Button again = new Button(this);
        again.setText("Try again");
        again.setOnClickListener(v -> retry());
        box.addView(t); box.addView(s); box.addView(again);
        return box;
    }
    private void retry() { offline.setVisibility(View.GONE); web.loadUrl(HOME + "?app=1"); }

    private ConnectivityManager.NetworkCallback netWatch;
    /** Back on a network (Tailscale switched on, say) while the "can't reach" page shows: try again by itself. */
    private void whenOnline() {
        try {
            netWatch = new ConnectivityManager.NetworkCallback() {
                @Override public void onAvailable(Network n) { main.postDelayed(() -> { if (offline.getVisibility() == View.VISIBLE) retry(); }, 1500); }
            };
            getSystemService(ConnectivityManager.class).registerDefaultNetworkCallback(netWatch);
        } catch (Exception ignored) { netWatch = null; }
    }

    int dp(int v) { return Math.round(v * getResources().getDisplayMetrics().density); }
}
