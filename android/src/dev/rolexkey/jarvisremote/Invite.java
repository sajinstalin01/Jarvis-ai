package dev.rolexkey.jarvisremote;

import java.net.URI;
import java.util.Locale;
import java.util.regex.Pattern;

/** Only a desktop origin and its opaque, 32-byte pairing secret are accepted. */
final class Invite {
    static final Pattern KEY = Pattern.compile("[A-Za-z0-9_-]{43}");
    final String origin;
    final String key;
    final boolean plain;

    private Invite(String origin, String key, boolean plain) {
        this.origin = origin;
        this.key = key;
        this.plain = plain;
    }

    static Invite parse(String address, String manualKey) {
        if (address == null || address.length() > 1024) throw invalid();
        URI uri;
        try {
            uri = new URI(address.trim());
        } catch (Exception e) {
            throw invalid();
        }
        String scheme = String.valueOf(uri.getScheme()).toLowerCase(Locale.ROOT);
        boolean plain = scheme.equals("http");
        String host = uri.getHost();
        if ((!plain && !scheme.equals("https")) || host == null || uri.getRawUserInfo() != null
                || uri.getRawQuery() != null || !(uri.getRawPath().isEmpty() || uri.getRawPath().equals("/"))
                || uri.getPort() == 0 || uri.getPort() > 65535 || uri.getRawAuthority().endsWith(":")) throw invalid();
        if (plain && !privateAddress(host))
            throw new IllegalArgumentException("Use the desktop’s private Wi-Fi or VPN address, or a trusted HTTPS link. A PC-only address cannot pair a phone.");
        if (host.equalsIgnoreCase("localhost") || host.startsWith("127.") || host.equals("[::1]")) throw invalid();
        String key = manualKey == null ? "" : manualKey.trim();
        String fragment = uri.getRawFragment();
        if (fragment != null) {
            if (!fragment.startsWith("pair=") || !key.isEmpty()) throw invalid();
            key = fragment.substring(5);
        }
        if (!KEY.matcher(key).matches())
            throw new IllegalArgumentException("Use the current QR code or enter the full pairing key from JARVIS.");
        String origin = scheme + "://" + host.toLowerCase(Locale.ROOT) + (uri.getPort() < 0 ? "" : ":" + uri.getPort());
        return new Invite(origin, key, plain);
    }

    private static boolean privateAddress(String host) {
        String[] parts = host.split("\\.", -1);
        if (parts.length != 4) return false;
        int[] bytes = new int[4];
        for (int i = 0; i < 4; i++) {
            if (!parts[i].matches("0|[1-9][0-9]{0,2}")) return false;
            bytes[i] = Integer.parseInt(parts[i]);
            if (bytes[i] > 255) return false;
        }
        return bytes[0] == 10 || (bytes[0] == 172 && bytes[1] >= 16 && bytes[1] <= 31)
                || (bytes[0] == 192 && bytes[1] == 168) || (bytes[0] == 100 && bytes[1] >= 64 && bytes[1] <= 127);
    }

    private static IllegalArgumentException invalid() {
        return new IllegalArgumentException("Scan the QR inside JARVIS Remote Access or paste its desktop address and pairing key.");
    }
}
