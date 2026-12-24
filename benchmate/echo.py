"""Takes its own voice out of what the microphone hears, so that people can cut in.

What is played is known exactly. How the room and the loudspeaker change it on the way to the
microphone is worked out again a few times a second, and then subtracted."""

from __future__ import annotations

import threading

import numpy as np

RATE = 16_000
TAPS = 800  # 50 ms of room
WINDOW = 2 * RATE  # what each estimate looks at
LATEST = int(0.7 * RATE)  # sound cards take up to this long to play something
EVERY = 3  # blocks between two estimates
HOP = 160
SLOPE = np.sqrt(np.hanning(2 * HOP + 1)[:-1]).astype(np.float32)
LEAK = 0.12  # how much of its own voice is left after subtracting, as power


class Echo:
    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self.now = 0  # how much the microphone has heard, in samples
            self.heard = np.zeros(WINDOW, np.float32)
            self.start = 0  # where in that count the played sound below begins
            self.played = np.zeros(0, np.float32)
            self.lag, self.room, self.count = 0, None, 0
            self.before = np.zeros(HOP, np.float32), np.zeros(HOP, np.float32)
            self.tail = np.zeros(HOP, np.float32)

    def play(self, sound: np.ndarray, rate: int, ahead: int = 0) -> None:
        """This starts to play now. ahead: samples the microphone has heard but not given yet."""
        size = int(len(sound) * RATE / rate)
        sound = np.interp(np.arange(size) * rate / RATE, np.arange(len(sound)), sound)
        with self._lock:
            at = self.now + ahead
            first = max(0, at - 3 * WINDOW)
            old = self._between(first, at)
            self.start, self.played = first, np.concatenate([old, sound.astype(np.float32)])

    def stop(self) -> None:
        with self._lock:
            self.played = self.played[:max(0, self.now + LATEST - self.start)]

    def _between(self, begin: int, end: int) -> np.ndarray:
        out = np.zeros(max(0, end - begin), np.float32)
        a, b = max(begin, self.start), min(end, self.start + len(self.played))
        if b > a:
            out[a - begin:b - begin] = self.played[a - self.start:b - self.start]
        return out

    @property
    def active(self) -> bool:
        """Something was played within what is looked at."""
        return self.start + len(self.played) + LATEST > self.now - RATE // 2 and len(
            self.played) > 0

    def clean(self, block: np.ndarray) -> np.ndarray:
        with self._lock:
            size = len(block)
            self.heard = np.concatenate([self.heard[size:], block])
            self.now += size
            if not self.active:
                return block
            self.count += 1
            if self.count % EVERY == 0 or self.room is None:
                self._estimate()
            if self.room is None:
                return block
            end = self.now - self.lag
            source = self._between(end - size - TAPS + 1, end)
            own = np.convolve(source, self.room, "valid").astype(np.float32)
            rest = block - own
            if np.dot(rest, rest) >= np.dot(block, block):  # a wrong estimate must not add noise
                return block
            return self._soften(rest, own)

    def _soften(self, rest: np.ndarray, own: np.ndarray) -> np.ndarray:
        """Turn down the pitches where a remainder of its own voice is all there is."""
        rest, own = np.concatenate([self.before[0], rest]), np.concatenate([self.before[1], own])
        self.before = rest[-HOP:], own[-HOP:]
        out = np.zeros(len(rest), np.float32)
        for i in range(0, len(rest) - HOP, HOP):
            left = np.fft.rfft(rest[i:i + 2 * HOP] * SLOPE)
            echo = np.abs(np.fft.rfft(own[i:i + 2 * HOP] * SLOPE)) ** 2
            keep = np.maximum(0.1, 1 - LEAK * echo / (np.abs(left) ** 2 + 1e-9))
            out[i:i + 2 * HOP] += np.fft.irfft(left * keep).astype(np.float32) * SLOPE
        out[:HOP] += self.tail
        self.tail = out[-HOP:].copy()
        return out[:-HOP]

    def _estimate(self) -> None:
        heard = self.heard
        source = self._between(self.now - WINDOW - LATEST, self.now)
        if np.dot(source, source) < 1e-3 or np.dot(heard, heard) < 1e-5:
            return
        # Which delay fits best
        size = 1 << int(np.ceil(np.log2(len(source) + len(heard))))
        one, two = np.fft.rfft(heard, size), np.fft.rfft(source, size)
        cross = one * np.conj(two)
        match = np.fft.irfft(cross / (np.abs(cross) + 1e-3 * np.abs(cross).max()), size)
        lags = np.concatenate([match[-LATEST:], match[:1]])  # source begins LATEST earlier
        delay = int(np.argmax(np.abs(lags)))  # 0 is a delay of 0 and LATEST the longest
        delay = max(0, delay - 64)  # a little before the peak
        begin = self.now - WINDOW - delay
        source = self._between(begin - TAPS + 1, begin + WINDOW).astype(np.float64)
        # The filter with the least left over (least squares through correlations)
        size = 1 << int(np.ceil(np.log2(2 * len(source))))
        spectrum = np.fft.rfft(source, size)
        own = np.fft.irfft(np.abs(spectrum) ** 2, size)[:TAPS]
        late = np.concatenate([np.zeros(TAPS - 1), heard])
        both = np.fft.irfft(np.fft.rfft(late, size) * np.conj(spectrum), size)[:TAPS]
        own[0] = own[0] * 1.001 + 1e-6
        index = np.abs(np.arange(TAPS)[:, None] - np.arange(TAPS))
        try:
            self.room, self.lag = np.linalg.solve(own[index], both), delay
        except np.linalg.LinAlgError:
            pass
