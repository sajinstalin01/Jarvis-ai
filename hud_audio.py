"""Analyze signed 16-bit PCM blocks in the audio worker before sending them to Qt."""
from math import sqrt
from struct import iter_unpack


def analyze_pcm(block, rate, channels):
    if not block or rate < 1 or channels < 1 or len(block) % (2 * channels):
        return None
    try:
        import numpy as np
    except ImportError:
        samples = [sample[0] / 32768 for sample in iter_unpack("<h", block)][::channels]
        stride = max(1, len(samples) // 32)
        wave = tuple(samples[::stride][:32])
        peak = min(1, sqrt(sum(x * x for x in samples) / len(samples)) * 5)
        return peak, wave, (0.0,) * 16
    signal = np.frombuffer(block, dtype="<i2").reshape(-1, channels).astype(np.float32).mean(axis=1)
    signal *= 1 / 32768
    peak = float(np.sqrt(np.mean(signal ** 2)))
    wave = np.take(signal, np.linspace(0, signal.size - 1, 32).astype(int)).clip(-1, 1)
    frequencies = np.fft.rfftfreq(signal.size, 1 / rate)
    windowed = (signal - signal.mean()) * np.hanning(signal.size)
    spectrum = abs(np.fft.rfft(windowed)) / max(1, signal.size / 2)
    edges = np.geomspace(65, max(66, min(9600, rate / 2)), 17)
    bands = tuple(float(np.max(spectrum[(frequencies >= lo) & (frequencies < hi)], initial=0))
                  for lo, hi in zip(edges, edges[1:]))
    return min(1.0, peak * 5), tuple(float(x) for x in wave), tuple(min(1.0, x * 10) for x in bands)
