"""One cleaned PCM stream shared by the route processor and split-path VAD.

Split path used to clean each microphone frame in the route processor and
then clean it again inside the VAD. The share keeps the cleaned samples
aligned with the original bytes so the VAD can score a window without a
second Krisp call.
"""

import threading


class CleanedFrameShare:
    """Recent original PCM and the cleaned PCM of the same length."""

    def __init__(self, *, max_bytes: int = 64_000) -> None:
        self._max_bytes = max_bytes
        self._lock = threading.Lock()
        self._original = bytearray()
        self._cleaned = bytearray()

    def publish(self, original: bytes, cleaned: bytes) -> None:
        if not original or len(original) != len(cleaned):
            return
        with self._lock:
            self._original.extend(original)
            self._cleaned.extend(cleaned)
            extra = len(self._original) - self._max_bytes
            if extra > 0:
                del self._original[:extra]
                del self._cleaned[:extra]

    def cleaned_for(self, window: bytes) -> bytes | None:
        if not window:
            return b""
        with self._lock:
            index = self._original.rfind(window)
            if index < 0:
                return None
            return bytes(self._cleaned[index : index + len(window)])
