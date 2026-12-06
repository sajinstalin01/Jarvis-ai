package dev.rolexkey.jarvisremote;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.widget.*;
import java.io.*;
import java.util.ArrayList;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONObject;

public final class MainActivity extends Activity {
    private static final int BASE = 0xff040c14, PANEL = 0xff0c2030, TEXT = 0xffe7f7fc, SOFT = 0xffa3c0cf, CYAN = 0xff65e4ef;
    private static final int SCAN = 10, CAMERA = 11, SAVE = 12;
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Runnable poll = this::refresh;
    private RemoteApi api;
    private int epoch;
    private boolean resumed, busy, polling, paused, muted;
    private long expires;
    private LinearLayout page, controls, actions;
    private TextView feedback, readings, identity;
    private JSONObject abilities = new JSONObject();
    private String share = "";
    private File staged;
    private String stagedName;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        showPairing("Open Controls → Remote Access on the PC.");
    }
    @Override protected void onResume() {
        super.onResume();
        resumed = true;
        if (api != null) schedule(0);
    }
    @Override protected void onPause() {
        resumed = false;
        main.removeCallbacks(poll);
        super.onPause();
    }
    @Override protected void onDestroy() {
        epoch++;
        main.removeCallbacksAndMessages(null);
        io.shutdownNow();
        clearFile();
        super.onDestroy();
    }

    private int dp(int n) { return Math.round(getResources().getDisplayMetrics().density * n); }
    private GradientDrawable surface(int colour, int edge) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(colour);
        shape.setStroke(dp(1), edge);
        shape.setCornerRadius(dp(12));
        return shape;
    }
    private void screen() {
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(BASE);
        scroll.setOnApplyWindowInsetsListener((v, insets) -> {
            v.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                    insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets;
        });
        page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(18), dp(16), dp(18), dp(24));
        scroll.addView(page);
        setContentView(scroll);
        text(page, "JARVIS  /  REMOTE", 15, CYAN, true);
    }
    private LinearLayout card(String title) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(16), dp(15), dp(16), dp(14));
        box.setBackground(surface(PANEL, 0xff235064));
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.topMargin = dp(14);
        page.addView(box, params);
        text(box, title, 22, TEXT, true);
        return box;
    }
    private TextView text(LinearLayout box, String value, int sp, int color, boolean bold) {
        TextView v = new TextView(this);
        v.setText(value); v.setTextColor(color); v.setTextSize(sp);
        v.setPadding(0, dp(3), 0, dp(5));
        if (bold) v.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        box.addView(v);
        return v;
    }
    private Button button(LinearLayout box, String title, Runnable click) {
        Button b = new Button(this);
        b.setAllCaps(false); b.setText(title); b.setTextColor(TEXT); b.setTextSize(15);
        b.setBackground(surface(0xff12374a, 0xff2b6378));
        b.setOnClickListener(v -> click.run());
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
        p.topMargin = dp(7); b.setMinHeight(dp(48)); box.addView(b, p);
        return b;
    }
    private void notice(String value) { feedback.setText(value); }
    private void showPairing(String status) {
        screen();
        ImageView emblem = new ImageView(this);
        emblem.setImageResource(R.drawable.launcher);
        LinearLayout.LayoutParams icon = new LinearLayout.LayoutParams(dp(80), dp(80));
        icon.gravity = Gravity.CENTER_HORIZONTAL;
        icon.topMargin = dp(20);
        page.addView(emblem, icon);
        LinearLayout box = card("Pair your desktop");
        text(box, "Scan the QR shown by your JARVIS desktop. Connect through its Wi-Fi, private VPN or HTTPS route.", 16, SOFT, false);
        button(box, "Scan desktop QR", this::scan);
        button(box, "Enter address and key", this::manual);
        feedback = text(page, status, 15, SOFT, false);
        feedback.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        controls = box;
    }
    private void scan() {
        if (busy) return;
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.CAMERA}, CAMERA);
        } else startActivityForResult(new Intent(this, ScannerActivity.class), SCAN);
    }
    @Override public void onRequestPermissionsResult(int request, String[] permissions, int[] grants) {
        super.onRequestPermissionsResult(request, permissions, grants);
        if (request == CAMERA && grants.length > 0 && grants[0] == PackageManager.PERMISSION_GRANTED) scan();
        else if (request == CAMERA) notice("Camera access is off. Use manual pairing or enable Camera in Android settings.");
    }
    private void manual() {
        if (busy) return;
        LinearLayout fields = new LinearLayout(this);
        fields.setOrientation(LinearLayout.VERTICAL);
        fields.setPadding(dp(20), 0, dp(20), 0);
        EditText address = new EditText(this), key = new EditText(this);
        address.setSingleLine(); address.setHint("Desktop address or full pairing link");
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        key.setSingleLine(); key.setHint("Pairing key (for address only)");
        key.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        fields.addView(address); fields.addView(key);
        AlertDialog d = new AlertDialog.Builder(this).setTitle("Manual pairing").setView(fields)
                .setNegativeButton("Cancel", null).setPositiveButton("Continue", null).create();
        d.show();
        d.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        d.getButton(-1).setOnClickListener(v -> {
            try {
                Invite pair = Invite.parse(address.getText().toString(), key.getText().toString());
                d.dismiss(); confirmInvite(pair);
            } catch (IllegalArgumentException e) { address.setError(e.getMessage()); }
        });
    }
    private void confirmInvite(Invite pair) {
        String note = pair.plain ? "\n\nUse this address only on your trusted Wi-Fi or private VPN." : "";
        new AlertDialog.Builder(this).setTitle("Pair with this desktop?")
                .setMessage(pair.origin + note).setNegativeButton("Cancel", null)
                .setPositiveButton("Pair", (d, which) -> connect(pair)).show();
    }
    private void connect(Invite pair) {
        if (busy) return;
        int ticket = ++epoch;
        busy = true;
        notice("Pairing with the desktop…");
        io.execute(() -> {
            try {
                RemoteApi paired = RemoteApi.pair(pair);
                main.post(() -> {
                    if (ticket != epoch) return;
                    api = paired; busy = false; expires = 0;
                    screen();
                    LinearLayout info = card("Desktop session");
                    identity = text(info, api.origin, 17, CYAN, true);
                    readings = text(info, "Reading desktop status…", 15, SOFT, false);
                    button(info, "Refresh status", this::refresh);
                    controls = card("Controls");
                    actions = new LinearLayout(this); actions.setOrientation(LinearLayout.VERTICAL); controls.addView(actions);
                    feedback = text(page, "Paired.", 15, SOFT, false);
                    feedback.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
                    button(page, "Disconnect", this::disconnect);
                    refresh();
                });
            } catch (Exception e) { main.post(() -> { if (ticket == epoch) { busy = false; notice(error(e)); } }); }
        });
    }

    private void schedule(long delay) {
        main.removeCallbacks(poll);
        if (resumed && api != null) main.postDelayed(poll, delay);
    }
    private static String error(Exception e) {
        if (e instanceof RemoteApi.Failure || e instanceof IllegalArgumentException) return e.getMessage();
        if (e instanceof javax.net.ssl.SSLException) return "TLS verification failed. Use a certificate trusted by Android or the desktop’s private VPN route.";
        if (e instanceof IOException) return "The connection or transfer failed. Check the desktop session and network, then refresh.";
        return "The desktop returned an unreadable response. Update both JARVIS and the Android app.";
    }
    private void forget(String reason) {
        epoch++; api = null; busy = false; polling = false; expires = 0;
        abilities = new JSONObject(); share = ""; clearFile(); main.removeCallbacks(poll);
        showPairing(reason);
    }
    private void failed(Exception e) {
        if (e instanceof RemoteApi.Failure && ((RemoteApi.Failure)e).status == 401) forget(error(e));
        else notice(error(e));
    }
    private void refresh() {
        if (api == null || !resumed) return;
        if (expires > 0 && SystemClock.elapsedRealtime() >= expires) { forget("Session expired. Scan a new desktop code."); return; }
        if (polling || busy) { schedule(1500); return; }
        RemoteApi current = api;
        polling = true;
        io.execute(() -> {
            try {
                JSONObject result = current.request("/api/status", null);
                main.post(() -> {
                    if (api != current) return;
                    polling = false;
                    JSONObject stat = result.optJSONObject("status"), devices = result.optJSONObject("devices");
                    if (stat == null) { notice("Missing desktop status."); schedule(5000); return; }
                    JSONObject caps = stat.optJSONObject("capabilities");
                    String folder = result.optString("shared_folder", "");
                    boolean isPaused = stat.optBoolean("commands_paused"), isMuted = stat.optBoolean("mic_muted");
                    if (caps == null) caps = new JSONObject();
                    boolean changed = !caps.toString().equals(abilities.toString()) || !folder.equals(share)
                            || paused != isPaused || muted != isMuted || actions.getChildCount() == 0;
                    abilities = caps; share = folder; paused = isPaused; muted = isMuted;
                    identity.setText(stat.optString("host", "JARVIS") + "  ·  " + current.origin);
                    long seconds = Math.max(0, (long)(result.optDouble("expires_at", 0) - result.optDouble("server_time", 0)));
                    expires = SystemClock.elapsedRealtime() + seconds * 1000;
                    String peers = devices == null ? "" : "\nDevices   " + devices.optInt("online") + " online / " + devices.optInt("paired") + " paired";
                    readings.setText("CPU   " + percent(stat,"cpu_percent") + "     RAM   " + percent(stat,"memory_percent")
                            + "     Disk   " + percent(stat,"disk_percent") + "\nVoice   " + stat.optString("voice_state","Unavailable")
                            + peers + "\nSession   " + String.format(Locale.ROOT,"%d:%02d",seconds / 60,seconds % 60));
                    if (changed) renderActions();
                    schedule(5000);
                });
            } catch (Exception e) { main.post(() -> { if (api == current) { polling = false; failed(e); schedule(5000); } }); }
        });
    }
    private String percent(JSONObject status, String key) {
        double n = status.optDouble(key, Double.NaN);
        return Double.isFinite(n) ? Math.round(n) + "%" : "—";
    }
    private void renderActions() {
        actions.removeAllViews();
        action("Show dashboard", "dashboard"); action("Daily briefing","briefing");
        action(paused ? "Resume commands" : "Pause commands", paused ? "resume" : "pause");
        action(muted ? "Unmute microphone" : "Mute microphone", muted ? "unmute assistant" : "mute assistant");
        action("Stop current work","stop");
        action("Pause speech","pause speech"); action("Resume speech","resume speech"); action("Stop speech","stop speech");
        if (!paused && abilities.optBoolean("audio")) {
            action("Volume up","pc volume up"); action("Volume down","pc volume down"); action("Mute system volume","pc volume mute");
        }
        if (!paused && abilities.optBoolean("launch") && abilities.optBoolean("apps")) button(actions,"Launch an installed app",this::installed);
        if (abilities.optBoolean("apps")) button(actions,"Running apps", this::windows);
        if (!share.isEmpty()) button(actions,"Shared folder · " + share, () -> files(""));
        if (!paused && abilities.optBoolean("lock")) button(actions,"Lock PC", () -> confirm("Lock this PC?", () -> command("pc lock")));
    }
    private void action(String title, String verb) { button(actions,title, () -> command(verb)); }
    private void confirm(String title, Runnable yes) {
        new AlertDialog.Builder(this).setMessage(title).setNegativeButton("Cancel",null).setPositiveButton("Confirm",(d,w) -> yes.run()).show();
    }
    interface Job<T> { T run(RemoteApi current) throws Exception; }
    interface Display<T> { void show(T value) throws Exception; }
    private <T> void request(String label, Job<T> op, Display<T> present) {
        if (busy || api == null) return;
        busy = true; notice(label + "…");
        RemoteApi current = api;
        io.execute(() -> {
            try {
                T result = op.run(current);
                main.post(() -> {
                    if (current != api || isDestroyed()) {
                        if (result instanceof File) ((File) result).delete();
                        return;
                    }
                    busy = false;
                    try { present.show(result); } catch (Exception e) { failed(e); }
                });
            } catch (Exception e) { main.post(() -> { if (current == api) { busy = false; failed(e); } }); }
        });
    }
    private void command(String cmd) {
        request("Requesting action", c -> c.request("/api/command",RemoteApi.body("command",cmd)),
                r -> { notice(r.optString("result","Desktop accepted the request.")); schedule(250); });
    }
    private void installed() {
        request("Reading installed apps", c -> c.request("/api/apps",null).getJSONArray("apps"), rows -> {
            String[] names = new String[rows.length()];
            for (int i=0; i<names.length; i++) names[i] = rows.getString(i);
            if (names.length==0) { notice("No installed apps reported."); return; }
            new AlertDialog.Builder(this).setTitle("Launch an installed app").setItems(names,(d,i) -> command("launch " + names[i]))
                    .setNegativeButton("Cancel",null).show();
            notice("Choose the app to launch.");
        });
    }
    private void windows() {
        request("Reading open windows", c -> c.request("/api/windows",null).getJSONArray("apps"), rows -> {
            String[] names = new String[rows.length()];
            for (int i=0; i<names.length; i++) names[i] = rows.getJSONObject(i).getString("name");
            if (names.length==0) { notice("No visible apps reported."); return; }
            new AlertDialog.Builder(this).setTitle("Running apps").setItems(names,(d,i) -> {
                JSONObject row = rows.optJSONObject(i);
                if (row == null || paused || !abilities.optBoolean("windows")) { notice("Window control is disabled on the desktop."); return; }
                String[] commands = {"focus","minimize","maximize","restore","close"};
                new AlertDialog.Builder(this).setTitle(names[i]).setItems(commands,(menu,k) -> {
                    String verb = commands[k];
                    Runnable apply = () -> request("Requesting " + verb,
                            c -> c.request("/api/windows",RemoteApi.body("id",row.optString("id")).put("action",verb).put("confirmed",verb.equals("close"))),
                            r -> notice(r.optString("result","Desktop accepted the request.")));
                    if (verb.equals("close")) confirm("Ask " + names[i] + " to close? Check the PC for save prompts.",apply); else apply.run();
                }).show();
            }).setNegativeButton("Done",null).show();
            notice("Choose a running app.");
        });
    }
    private void files(String path) {
        request("Reading shared folder", c -> c.request("/api/files?path=" + RemoteApi.pathArgument(path),null), result -> {
            JSONArray entries = result.getJSONArray("entries");
            ArrayList<String> names = new ArrayList<>();
            for (int i=0; i<entries.length(); i++) {
                JSONObject f = entries.getJSONObject(i);
                names.add((f.optString("kind").equals("folder") ? "▸  " : "") + f.getString("name"));
            }
            AlertDialog.Builder dialog = new AlertDialog.Builder(this).setTitle(result.optString("folder","Shared folder"))
                    .setItems(names.toArray(new String[0]), (d,i) -> {
                        JSONObject f = entries.optJSONObject(i);
                        if (f == null) return;
                        if (f.optString("kind").equals("folder")) files(f.optString("path"));
                        else if (f.optBoolean("download")) download(f);
                        else notice("This file exceeds the desktop sharing limit.");
                    }).setNegativeButton("Done", null);
            if (!result.isNull("parent")) dialog.setNeutralButton("Up",(d,i) -> files(result.optString("parent")));
            dialog.show();
            notice(result.optBoolean("limited") ? "The desktop limited this directory listing." : names.size() + " items.");
        });
    }
    private void download(JSONObject file) {
        clearFile();
        request("Downloading", c -> {
            File temp = File.createTempFile("share-", ".part", getCacheDir());
            try (FileOutputStream out = new FileOutputStream(temp)) {
                c.download(file.getString("path"),file.getLong("size"),out);
            } catch (Exception e) { temp.delete(); throw e; }
            return temp;
        }, temp -> {
            staged = temp; stagedName = file.getString("name");
            Intent create = new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/octet-stream")
                    .addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_TITLE,stagedName);
            startActivityForResult(create, SAVE);
        });
    }
    private void clearFile() { if (staged != null) { staged.delete(); staged = null; } }
    @Override public void onBackPressed() {
        if (api == null) super.onBackPressed();
        else confirm("Disconnect from this desktop?", this::disconnect);
    }
    private void disconnect() {
        if (busy) { notice("Wait for the current request to finish."); return; }
        RemoteApi current = api;
        if (current == null) return;
        forget("Disconnected.");
        io.execute(() -> { try { current.request("/api/disconnect",new JSONObject()); } catch (Exception ignored) {} });
    }
    @Override protected void onActivityResult(int code,int result,Intent data) {
        super.onActivityResult(code,result,data);
        if (code == SCAN && result == RESULT_OK && data != null) {
            try { confirmInvite(Invite.parse(data.getStringExtra("invite"),"")); } catch (IllegalArgumentException e) { notice(e.getMessage()); }
        } else if (code == SAVE && staged != null) {
            if (result != RESULT_OK || data == null || data.getData() == null) { clearFile(); notice("Save cancelled."); return; }
            File local = staged; staged = null;
            Uri destination = data.getData();
            request("Saving file", c -> {
                try (InputStream in = new FileInputStream(local); OutputStream out = getContentResolver().openOutputStream(destination,"wt")) {
                    if (out == null) throw new IOException();
                    byte[] chunk = new byte[8192];
                    for (int n; (n=in.read(chunk)) != -1;) out.write(chunk,0,n);
                } finally { local.delete(); }
                return stagedName;
            }, name -> notice("Saved " + name + "."));
        }
    }
}
