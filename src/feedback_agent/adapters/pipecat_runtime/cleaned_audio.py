"""One cleaned PCM stream shared by the route processor and split-path VAD.

The route processor cleans audio in the background and publishes the cleaned
samples next to the original bytes. The VAD scores a window by looking up its
cleaned copy, waiting briefly when the cleaner is a network hop behind.
"""

import threading
import time


class CleanedFrameShare:
    """Recent original PCM and the cleaned PCM of the same length."""

    # Twenty seconds of 16 kHz PCM16. A catch-up publishes every held frame at once, up to
    # three times the route backlog limit, so a smaller buffer would drop windows the VAD
    # has not scored yet and leave it waiting on audio that will never arrive.
    def __init__(self, *, max_bytes: int = 640_000) -> None:
        self._max_bytes = max_bytes
        self._ready = threading.Condition()
        self._original = bytearray()
        self._cleaned = bytearray()
        self._closed = False

    def close(self) -> None:
        """Release both PCM buffers and wake VAD readers when the call ends."""
        with self._ready:
            self._closed = True
            self._original.clear()
            self._cleaned.clear()
            self._ready.notify_all()

    def publish(self, original: bytes, cleaned: bytes) -> None:
        if not original or len(original) != len(cleaned):
            return
        with self._ready:
            if self._closed:
                return
            self._original.extend(original)
            self._cleaned.extend(cleaned)
            extra = len(self._original) - self._max_bytes
            if extra > 0:
                del self._original[:extra]
                del self._cleaned[:extra]
            self._ready.notify_all()

    def cleaned_for(self, window: bytes, *, timeout_s: float = 0.0) -> bytes | None:
        """The cleaned copy of ``window``, or None if it is not published in time."""
        if not window:
            return b""
        deadline = time.monotonic() + max(timeout_s, 0.0)
        with self._ready:
            while not self._closed:
                index = self._original.rfind(window)
                if index >= 0:
                    return bytes(self._cleaned[index : index + len(window)])
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._ready.wait(remaining)
            return None
