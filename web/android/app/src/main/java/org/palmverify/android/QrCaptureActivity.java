package org.palmverify.android;

import android.view.View;

import com.journeyapps.barcodescanner.CaptureActivity;
import com.journeyapps.barcodescanner.DecoratedBarcodeView;

public final class QrCaptureActivity extends CaptureActivity {
    @Override
    protected DecoratedBarcodeView initializeContent() {
        setContentView(R.layout.qr_capture);
        View close = findViewById(R.id.close_scanner);
        close.setOnClickListener(view -> finish());
        close.setOnApplyWindowInsetsListener((view, insets) -> {
            int top = insets.getSystemWindowInsetTop();
            view.setTranslationY(top + 8 * getResources().getDisplayMetrics().density);
            return insets;
        });
        return findViewById(R.id.zxing_barcode_scanner);
    }
}
