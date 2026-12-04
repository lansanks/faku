package local.cadence.training;

import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

public final class MainActivity extends Activity {
    private static final String ENTRY = "file:///android_asset/index.html?native=1";
    private WebView app;

    @Override
    public void onCreate(Bundle savedState) {
        super.onCreate(savedState);
        app = new WebView(this);
        app.setBackgroundColor(Color.rgb(225, 226, 223));
        WebSettings settings = app.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setBlockNetworkLoads(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        app.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !ENTRY.equals(request.getUrl().toString().split("#", 2)[0]);
            }
        });
        setContentView(app);
        app.loadUrl(ENTRY);
    }

    @Override
    public void onBackPressed() {
        String url = app.getUrl();
        if (url != null && (url.endsWith("#guide") || url.endsWith("#activity") || url.endsWith("#ride"))) {
            app.evaluateJavascript("location.hash = 'challenges'", null);
        } else {
            super.onBackPressed();
        }
    }

    @Override
    protected void onDestroy() {
        setContentView(new android.widget.FrameLayout(this));
        app.destroy();
        super.onDestroy();
    }
}
