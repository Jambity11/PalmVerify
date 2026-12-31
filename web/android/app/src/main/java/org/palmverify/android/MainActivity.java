package org.palmverify.android;

import android.Manifest;
import android.app.AlertDialog;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Bundle;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.PermissionRequest;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import androidx.activity.ComponentActivity;
import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;

import com.journeyapps.barcodescanner.ScanContract;
import com.journeyapps.barcodescanner.ScanOptions;

import java.net.URI;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;

public final class MainActivity extends ComponentActivity {
    private static final String LAST_ORIGIN = "last_origin";
    private static final String INVALID_QR = "Scan the pairing code on the PalmVerify console.";
    private static final String CAMERA_PERMISSION = "Allow PalmVerify camera access in Android settings.";
    private final Set<String> cameraOrigins = new HashSet<>();
    private FrameLayout screen;
    private SharedPreferences preferences;
    private WebView browser;
    private PermissionRequest cameraRequest;
    private AlertDialog cameraConsent;
    private String origin;

    private final ActivityResultLauncher<ScanOptions> qrScanner = registerForActivityResult(
            new ScanContract(), result -> {
                String content = result.getContents();
                if (content == null) {
                    return;
                }
                URI link = PairingLink.fromQr(content);
                if (link == null) {
                    showHome(INVALID_QR);
                    return;
                }
                openScanner(link);
            });

    private final ActivityResultLauncher<String> qrPermission = registerForActivityResult(
            new ActivityResultContracts.RequestPermission(), granted -> {
                if (granted) {
                    launchQrScanner();
                } else {
                    showHome(CAMERA_PERMISSION);
                }
            });

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        preferences = getSharedPreferences("pairing", MODE_PRIVATE);
        screen = new FrameLayout(this);
        screen.setBackgroundColor(color(R.color.paper));
        setContentView(screen);
        getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR
                        | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        if (Build.VERSION.SDK_INT < 35) {
            getWindow().setStatusBarColor(Color.TRANSPARENT);
            getWindow().setNavigationBarColor(Color.TRANSPARENT);
        }
        screen.setOnApplyWindowInsetsListener((view, insets) -> {
            view.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                    insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets;
        });
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                if (browser != null) {
                    showHome(null);
                } else {
                    finish();
                }
            }
        });
        showHome(null);
    }

    private void showHome(String message) {
        releaseScanner();
        screen.removeAllViews();
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        screen.addView(scroll, new FrameLayout.LayoutParams(-1, -1));
        LinearLayout content = column();
        content.setPadding(dp(24), dp(22), dp(24), dp(24));
        content.setGravity(Gravity.CENTER_HORIZONTAL);
        scroll.addView(content, new ScrollView.LayoutParams(-1, -2));

        LinearLayout brand = new LinearLayout(this);
        brand.setGravity(Gravity.CENTER_VERTICAL);
        ImageView mark = new ImageView(this);
        mark.setImageResource(R.drawable.app_icon);
        brand.addView(mark, new LinearLayout.LayoutParams(dp(34), dp(34)));
        TextView name = label("PalmVerify", 19, R.color.ink, true);
        name.setPadding(dp(10), 0, 0, 0);
        brand.addView(name);
        add(content, brand, -2, 0);

        ImageView illustration = new ImageView(this);
        illustration.setImageResource(R.drawable.qr_illustration);
        illustration.setPadding(dp(22), dp(12), dp(22), dp(12));
        illustration.setScaleType(ImageView.ScaleType.FIT_CENTER);
        illustration.setBackground(background(R.color.frame, 24, 0));
        add(content, illustration, dp(162), 24);
        add(content, label("Connect to desktop", 31, R.color.ink, true), -2, 20);
        TextView hint = label("Open the PalmVerify console and scan the QR code.", 15, R.color.muted, false);
        hint.setLineSpacing(dp(4), 1);
        add(content, hint, -2, 6);

        Button scan = action("Scan QR code", true);
        scan.setOnClickListener(v -> {
            if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
                launchQrScanner();
            } else {
                qrPermission.launch(Manifest.permission.CAMERA);
            }
        });
        add(content, scan, dp(54), 22);

        String previous = preferences.getString(LAST_ORIGIN, null);
        if (previous != null) {
            URI recent = URI.create(previous);
            Button reconnect = action("Reconnect", false);
            reconnect.setOnClickListener(v -> openScanner(recent.resolve("/scan")));
            add(content, reconnect, dp(48), 10);
            TextView host = label(recent.getAuthority(), 12, R.color.muted, false);
            add(content, host, -2, 4);
        }
        if (message != null) {
            TextView status = label(message, 14, R.color.ink, false);
            status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
            status.setPadding(dp(12), dp(10), dp(12), dp(10));
            status.setBackground(background(android.R.color.white, 10, R.color.line));
            add(content, status, -2, 16);
        }
    }

    private void launchQrScanner() {
        ScanOptions options = new ScanOptions();
        options.setCaptureActivity(QrCaptureActivity.class);
        options.setDesiredBarcodeFormats(ScanOptions.QR_CODE);
        options.setPrompt("Scan the QR code on the console");
        options.setBeepEnabled(false);
        options.setOrientationLocked(false);
        qrScanner.launch(options);
    }

    private void openScanner(URI link) {
        releaseScanner();
        screen.removeAllViews();
        origin = PairingLink.origin(link);
        LinearLayout content = column();
        screen.addView(content, new FrameLayout.LayoutParams(-1, -1));

        LinearLayout header = new LinearLayout(this);
        header.setGravity(Gravity.CENTER_VERTICAL);
        header.setPadding(dp(16), dp(4), dp(12), dp(4));
        TextView host = label(link.getAuthority(), 13, R.color.ink, true);
        host.setMaxLines(1);
        host.setEllipsize(TextUtils.TruncateAt.END);
        header.addView(host, new LinearLayout.LayoutParams(0, -2, 1));
        Button back = action("Switch computer", false);
        back.setOnClickListener(view -> showHome(null));
        header.addView(back, new LinearLayout.LayoutParams(-2, dp(44)));
        content.addView(header, new LinearLayout.LayoutParams(-1, -2));

        WebView page = new WebView(this);
        browser = page;
        page.setBackgroundColor(color(R.color.paper));
        page.getSettings().setJavaScriptEnabled(true);
        page.getSettings().setDomStorageEnabled(true);
        page.getSettings().setAllowFileAccess(false);
        page.getSettings().setAllowContentAccess(false);
        page.getSettings().setUserAgentString(page.getSettings().getUserAgentString() + " PalmVerifyAndroid/1.0");
        page.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                if (!request.isForMainFrame()) {
                    return false;
                }
                return view != browser || !isScannerNavigation(request.getUrl().toString());
            }

            @Override
            public void onPageCommitVisible(WebView view, String url) {
                if (view == browser) {
                    preferences.edit().putString(LAST_ORIGIN, origin).apply();
                }
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) {
                    connectionFailed(view);
                }
            }

            @Override
            public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
                if (request.isForMainFrame()) {
                    connectionFailed(view);
                }
            }
        });
        page.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(PermissionRequest request) {
                allowCamera(request);
            }

            @Override
            public void onPermissionRequestCanceled(PermissionRequest request) {
                if (cameraRequest == request) {
                    cameraRequest = null;
                    cameraConsent.dismiss();
                }
            }
        });
        content.addView(page, new LinearLayout.LayoutParams(-1, 0, 1));
        page.loadUrl(origin + "/scan" + (link.getRawFragment() == null ? "" : "#" + link.getRawFragment()));
    }

    private void connectionFailed(WebView view) {
        view.post(() -> {
            if (view == browser) {
                showHome("Host unavailable. Keep PalmVerify and the tunnel running, then try again.");
            }
        });
    }

    private boolean isScannerNavigation(String address) {
        try {
            URI destination = URI.create(address);
            return origin.equals(PairingLink.origin(destination)) && "/scan".equals(destination.getRawPath());
        } catch (IllegalArgumentException ignored) {
            return false;
        }
    }

    private void allowCamera(PermissionRequest request) {
        String requestedOrigin = PairingLink.origin(URI.create(request.getOrigin().toString()));
        String video = PermissionRequest.RESOURCE_VIDEO_CAPTURE;
        if (origin == null || !origin.equals(requestedOrigin) || cameraRequest != null
                || checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED
                || !Arrays.asList(request.getResources()).contains(video)) {
            request.deny();
            return;
        }
        if (cameraOrigins.contains(origin)) {
            request.grant(new String[]{video});
            return;
        }
        cameraRequest = request;
        cameraConsent = new AlertDialog.Builder(this)
                .setTitle("Allow camera access?")
                .setMessage("Allow " + URI.create(origin).getAuthority() + " to capture palm images.")
                .setPositiveButton("Allow", (dialog, which) -> {
                    cameraOrigins.add(requestedOrigin);
                    resolveCamera(request, true);
                })
                .setNegativeButton("Cancel", (dialog, which) -> resolveCamera(request, false))
                .setOnCancelListener(dialog -> resolveCamera(request, false))
                .show();
    }

    private void resolveCamera(PermissionRequest request, boolean grant) {
        if (cameraRequest != request) {
            return;
        }
        cameraRequest = null;
        if (grant) {
            request.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
        } else {
            request.deny();
        }
    }

    private void releaseScanner() {
        if (cameraRequest != null) {
            resolveCamera(cameraRequest, false);
            cameraConsent.dismiss();
        }
        if (browser != null) {
            WebView page = browser;
            browser = null;
            page.stopLoading();
            ((ViewGroup) page.getParent()).removeView(page);
            page.destroy();
        }
        origin = null;
    }

    @Override
    protected void onPause() {
        if (browser != null) {
            browser.evaluateJavascript("window.dispatchEvent(new Event('palmverify:pause'))", null);
            browser.onPause();
        }
        super.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (browser != null) {
            browser.onResume();
        }
    }

    @Override
    protected void onDestroy() {
        releaseScanner();
        super.onDestroy();
    }

    private LinearLayout column() {
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        return layout;
    }

    private TextView label(String text, int size, int textColor, boolean bold) {
        TextView label = new TextView(this);
        label.setText(text);
        label.setTextSize(size);
        label.setTextColor(color(textColor));
        if (bold) {
            label.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        }
        return label;
    }

    private Button action(String title, boolean primary) {
        Button button = new Button(this, null, android.R.attr.borderlessButtonStyle);
        button.setAllCaps(false);
        button.setText(title);
        button.setTextSize(14);
        button.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        button.setTextColor(color(primary ? android.R.color.white : R.color.action));
        button.setBackground(background(primary ? R.color.action : android.R.color.white, 12, primary ? 0 : R.color.line));
        button.setForeground(new android.graphics.drawable.RippleDrawable(
                android.content.res.ColorStateList.valueOf(0x282D75DD), null,
                background(android.R.color.white, 12, 0)));
        return button;
    }

    private GradientDrawable background(int fill, int radius, int stroke) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(color(fill));
        shape.setCornerRadius(dp(radius));
        if (stroke != 0) {
            shape.setStroke(dp(1), color(stroke));
        }
        return shape;
    }

    private void add(LinearLayout parent, View child, int height, int topMargin) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, height);
        params.topMargin = dp(topMargin);
        parent.addView(child, params);
    }

    private int color(int resource) {
        return getColor(resource);
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }
}
