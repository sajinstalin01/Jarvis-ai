package dev.rolexkey.jarvisremote;

import org.json.JSONException;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;

final class RemoteApi {
    static final int MAX_FILE = 32 * 1024 * 1024;
    final String origin;
    private final String credential;

    private RemoteApi(String origin, String credential) {
        this.origin = origin;
        this.credential = credential;
    }

    static RemoteApi pair(Invite invite) throws Exception {
        JSONObject response = new RemoteApi(invite.origin, invite.key).request("/api/pair", body("label", "JARVIS Android"));
        String deviceKey = response.getString("token");
        if (!Invite.KEY.matcher(deviceKey).matches()) throw new IOException("The desktop returned an invalid pairing response.");
        return new RemoteApi(invite.origin, deviceKey);
    }

    static JSONObject body(String name, Object value) throws JSONException {
        return new JSONObject().put(name, value);
    }

    static class Failure extends IOException {
        final int status;
        Failure(int status, String message) { super(message); this.status = status; }
    }

    private HttpURLConnection connection(String path) throws IOException {
        // All routes are relative constants in this client. Never forward credentials to a redirect or proxy on HTTP.
        URL url = new URL(origin + path);
        HttpURLConnection c = (HttpURLConnection) (url.getProtocol().equals("http") ? url.openConnection(Proxy.NO_PROXY) : url.openConnection());
        c.setInstanceFollowRedirects(false);
        c.setConnectTimeout(5500);
        c.setReadTimeout(9000);
        c.setUseCaches(false);
        c.setRequestProperty("Authorization", "Bearer " + credential);
        c.setRequestProperty("User-Agent", "JARVIS-Remote/1.0 (Android)");
        return c;
    }

    JSONObject request(String path, JSONObject body) throws Exception {
        HttpURLConnection c = connection(path);
        try {
            if (body != null) {
                byte[] payload = body.toString().getBytes(StandardCharsets.UTF_8);
                c.setRequestMethod("POST");
                c.setDoOutput(true);
                c.setFixedLengthStreamingMode(payload.length);
                c.setRequestProperty("Content-Type", "application/json");
                try (OutputStream output = c.getOutputStream()) { output.write(payload); }
            }
            check(c);
            try (InputStream input = c.getInputStream()) {
                ByteArrayOutputStream data = new ByteArrayOutputStream();
                copy(input, data, 1024 * 1024);
                JSONObject result = new JSONObject(data.toString("UTF-8"));
                if (!result.optBoolean("ok")) throw new IOException("The desktop could not complete that request.");
                return result;
            }
        } finally { c.disconnect(); }
    }

    static String pathArgument(String path) throws IOException { return URLEncoder.encode(path, "UTF-8"); }

    void download(String path, long expected, OutputStream output) throws Exception {
        if (expected < 0 || expected > MAX_FILE) throw new IOException("File exceeds the desktop sharing limit.");
        HttpURLConnection c = connection("/api/files/download?path=" + pathArgument(path));
        c.setReadTimeout(30000);
        try {
            check(c);
            if (c.getContentLengthLong() != expected) throw new IOException("The shared file changed. Refresh and select it again.");
            try (InputStream input = c.getInputStream()) {
                if (copy(input, output, expected) != expected) throw new IOException("The download was interrupted.");
            }
        } finally { c.disconnect(); }
    }

    private static void check(HttpURLConnection c) throws IOException {
        int status = c.getResponseCode();
        if (status >= 200 && status < 300) return;
        String message = status == 401 ? "Pairing expired or revoked. Scan the current code on the PC."
                : status == 403 ? "The desktop denied access. Check its permissions and connection mode."
                : "The desktop returned HTTP " + status + ".";
        throw new Failure(status, message);
    }

    private static long copy(InputStream from, OutputStream to, long limit) throws IOException {
        byte[] chunk = new byte[8192];
        long total = 0;
        for (int count; (count = from.read(chunk)) != -1;) {
            total += count;
            if (total > limit || Thread.currentThread().isInterrupted()) throw new IOException("Transfer interrupted or oversized.");
            to.write(chunk, 0, count);
        }
        return total;
    }
}
