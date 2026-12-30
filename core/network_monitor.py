"""Application-level, observed socket traffic (not a packet capture)."""
import threading
import time
from collections import deque

class Monitor:
    def __init__(self):
        self._lock = threading.Lock()
        self._events = deque(maxlen=1200)
        self._traffic = deque()
        self.tx = self.rx = 0
        self.rtt = None
        self.audio_received = self.audio_lost = 0

    def record(self, proto, direction, kind, endpoint, size=0):
        now = time.monotonic()
        with self._lock:
            if direction == "TX": self.tx += size
            if direction == "RX": self.rx += size
            self._events.append((time.strftime("%H:%M:%S"), proto, direction, kind, str(endpoint), size))
            if size:
                self._traffic.append((now, direction, size))
            while self._traffic and now-self._traffic[0][0] > 5:
                self._traffic.popleft()

    def set_rtt(self, milliseconds):
        with self._lock: self.rtt = milliseconds

    def audio_sample(self, received=0, lost=0):
        with self._lock:
            self.audio_received += received
            self.audio_lost += lost

    def snapshot(self):
        now = time.monotonic()
        with self._lock:
            while self._traffic and now-self._traffic[0][0] > 5:
                self._traffic.popleft()
            return {"tx": self.tx, "rx": self.rx, "rtt": self.rtt,
                    "tx_rate": sum(x[2] for x in self._traffic if x[1]=="TX")/5,
                    "rx_rate": sum(x[2] for x in self._traffic if x[1]=="RX")/5,
                    "audio_received": self.audio_received, "audio_lost": self.audio_lost,
                    "events": list(self._events)}
