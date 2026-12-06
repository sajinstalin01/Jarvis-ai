package dev.rolexkey.jarvisremote;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.ImageFormat;
import android.hardware.Camera;
import android.os.Bundle;
import android.view.Gravity;
import android.view.Surface;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.TextView;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** A foreground-only camera. Decode one preview frame at a time without retaining photos. */
@SuppressWarnings("deprecation")
public final class ScannerActivity extends Activity implements SurfaceHolder.Callback {
    private final ExecutorService decoder = Executors.newSingleThreadExecutor();
    private Camera camera;
    private SurfaceView preview;
    private TextView hint;
    private boolean resumed;
    private int generation;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        FrameLayout screen = new FrameLayout(this);
        screen.setBackgroundColor(Color.BLACK);
        screen.setFitsSystemWindows(true);
        preview = new SurfaceView(this);
        preview.getHolder().addCallback(this);
        screen.addView(preview, new FrameLayout.LayoutParams(-1, -1));
        hint = new TextView(this);
        hint.setText("Point the camera at Remote Access on your JARVIS desktop.");
        hint.setTextSize(18);
        hint.setPadding(28, 24, 28, 24);
        hint.setTextColor(Color.WHITE);
        hint.setBackgroundColor(0xDA071824);
        screen.addView(hint, new FrameLayout.LayoutParams(-1, -2, Gravity.TOP));
        Button back = new Button(this);
        back.setText("Cancel scan");
        back.setOnClickListener(v -> finish());
        screen.addView(back, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, -2, Gravity.BOTTOM));
        setContentView(screen);
    }
    @Override protected void onResume() { super.onResume(); resumed = true; start(); }
    @Override protected void onPause() { resumed = false; stop(); super.onPause(); }
    @Override protected void onDestroy() { decoder.shutdownNow(); super.onDestroy(); }
    @Override public void surfaceCreated(SurfaceHolder holder) { start(); }
    @Override public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {}
    @Override public void surfaceDestroyed(SurfaceHolder holder) { stop(); }

    private void start() {
        if (!resumed || camera != null || !preview.getHolder().getSurface().isValid()) return;
        try {
            int count = Camera.getNumberOfCameras(), id = 0;
            if (count == 0) throw new IllegalStateException();
            Camera.CameraInfo info = new Camera.CameraInfo();
            for (int i = 0; i < count; i++) {
                Camera.getCameraInfo(i, info);
                if (info.facing == Camera.CameraInfo.CAMERA_FACING_BACK) { id = i; break; }
            }
            Camera.getCameraInfo(id, info);
            camera = Camera.open(id);
            Camera.Parameters params = camera.getParameters();
            Camera.Size selected = null;
            for (Camera.Size candidate : params.getSupportedPreviewSizes()) {
                if (candidate.width <= 1280 && (selected == null || candidate.width > selected.width)) selected = candidate;
            }
            if (selected != null) params.setPreviewSize(selected.width, selected.height);
            params.setPreviewFormat(ImageFormat.NV21);
            List<String> modes = params.getSupportedFocusModes();
            if (modes != null && modes.contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE))
                params.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
            camera.setParameters(params);
            int rotation = getWindowManager().getDefaultDisplay().getRotation();
            int degrees = rotation == Surface.ROTATION_90 ? 90 : rotation == Surface.ROTATION_180 ? 180 : rotation == Surface.ROTATION_270 ? 270 : 0;
            int angle = info.facing == Camera.CameraInfo.CAMERA_FACING_FRONT ? (360 - (info.orientation + degrees) % 360) % 360
                    : (info.orientation - degrees + 360) % 360;
            camera.setDisplayOrientation(angle);
            camera.setPreviewDisplay(preview.getHolder());
            camera.startPreview();
            nextFrame(++generation);
        } catch (Exception failure) {
            stop();
            hint.setText("Camera unavailable. Close other camera apps or use Manual pairing.");
        }
    }

    private void nextFrame(int ticket) {
        if (camera == null || ticket != generation) return;
        camera.setOneShotPreviewCallback((data, source) -> {
            if (source != camera || ticket != generation) return;
            Camera.Size size = source.getParameters().getPreviewSize();
            decoder.execute(() -> {
                String result = Qr.read(data, size.width, size.height);
                runOnUiThread(() -> {
                    if (!resumed || ticket != generation || camera == null) return;
                    if (result != null) {
                        try {
                            Invite.parse(result, "");
                            setResult(RESULT_OK, new Intent().putExtra("invite", result));
                            stop();
                            finish();
                            return;
                        } catch (IllegalArgumentException error) { hint.setText(error.getMessage()); }
                    }
                    preview.postDelayed(() -> nextFrame(ticket), 90);
                });
            });
        });
    }

    private void stop() {
        generation++;
        if (camera != null) {
            Camera previous = camera;
            camera = null;
            try { previous.setPreviewCallback(null); previous.stopPreview(); } catch (RuntimeException ignored) {}
            previous.release();
        }
    }
}
