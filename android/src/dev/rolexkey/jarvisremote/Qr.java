package dev.rolexkey.jarvisremote;

import com.google.zxing.BinaryBitmap;
import com.google.zxing.PlanarYUVLuminanceSource;
import com.google.zxing.ReaderException;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;

final class Qr {
    static String read(byte[] yuv, int width, int height) {
        if (width <= 0 || height <= 0 || yuv == null || (long) width * height > yuv.length) return null;
        PlanarYUVLuminanceSource frame = new PlanarYUVLuminanceSource(yuv, width, height, 0, 0, width, height, false);
        try {
            return new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(frame))).getText();
        } catch (ReaderException ignored) {
            return null;
        }
    }
}
