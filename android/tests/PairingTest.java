package dev.rolexkey.jarvisremote;

import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.Arrays;

public final class PairingTest {
    private static void check(boolean ok, String message) {
        if (!ok) throw new AssertionError(message);
    }
    private static void reject(String address, String key) {
        try {
            Invite.parse(address, key);
        } catch (IllegalArgumentException expected) {
            return;
        }
        throw new AssertionError("Unexpectedly accepted an invalid invitation");
    }
    public static void main(String[] args) throws Exception {
        // Raw luminance produced by the same Python QR encoder used by the desktop.
        byte[] frame = Files.readAllBytes(Paths.get(args[0]));
        int size = (int) Math.sqrt(frame.length);
        String qr = Qr.read(frame, size, size);
        Invite invite = Invite.parse(qr, "");
        check(invite.origin.equals(args[1]) && invite.key.equals(args[2]), "Pairing QR round trip");
        byte[] rotated = new byte[frame.length];
        for (int y = 0; y < size; y++) {
            for (int x = 0; x < size; x++) rotated[x * size + size - 1 - y] = frame[y * size + x];
        }
        check(qr.equals(Qr.read(rotated, size, size)), "Rotated QR");
        Arrays.fill(frame, (byte) 255);
        check(Qr.read(frame, size, size) == null && Qr.read(null, 0, 0) == null, "Empty camera frames");
        String key = invite.key;
        for (String origin : new String[]{"https://desk.example", "http://10.42.0.1:8765",
                "http://172.31.2.6", "http://100.64.0.5", "http://192.168.1.10"}) {
            check(Invite.parse(origin + "/", key).origin.equals(origin), "Manual pairing");
        }
        for (String bad : new String[]{"http://127.0.0.1", "http://192.168.1.005", "http://100.128.0.1",
                "http://8.8.8.8", "http://example.com", "https://localhost", "https://desk.example/path",
                "https://secret@desk.example", "https://desk.example?key=val", "file:///tmp/pass",
                "https://desk.example:99999", "http://172.32.0.1"}) reject(bad, key);
        reject(qr, key);
        reject(invite.origin, "short");
        reject(qr + "&extra=x", "");
        System.out.println("Desktop QR, rotated QR, blank frames and invitation validation passed.");
    }
}
