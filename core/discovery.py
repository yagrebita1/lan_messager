"""UDP broadcast discovery, manual unicast discovery, presence and expiry."""
import ipaddress
import socket
import threading
import time
from dataclasses import dataclass
try:
    import psutil
except ImportError:
    psutil = None  # Android/Termux: use limited broadcast and manual unicast.
from .protocol import UDP_PORT, TCP_PORT, AUDIO_PORT, encode, decode, envelope, check, valid_id

DISCOVERY_PORT = UDP_PORT
BROADCAST_INTERVAL = 3
PEER_TIMEOUT = 10

@dataclass(frozen=True)
class Peer:
    id: str
    name: str
    ip: str
    tcp_port: int
    audio_port: int
    status: str
    last_seen: float

def broadcast_addresses():
    addresses = {"255.255.255.255"}
    if psutil is None:
        return sorted(addresses)
    try:
        interfaces = psutil.net_if_addrs()
    except (OSError, psutil.Error):
        return sorted(addresses)
    for entries in interfaces.values():
        for entry in entries:
            if entry.family == socket.AF_INET and entry.netmask and not entry.address.startswith("127."):
                try:
                    addresses.add(str(ipaddress.IPv4Interface(f"{entry.address}/{entry.netmask}").network.broadcast_address))
                except ValueError:
                    pass
    return sorted(addresses)

class PeerDiscovery:
    def __init__(self, node_id, name, cipher, monitor, callback, tcp_port=TCP_PORT,
                 udp_port=UDP_PORT, audio_port=AUDIO_PORT, host="0.0.0.0"):
        self.node_id, self.name, self.cipher, self.monitor = node_id, name, cipher, monitor
        self.callback, self.tcp_port, self.udp_port, self.audio_port = callback, tcp_port, udp_port, audio_port
        self.host, self.status = host, "En ligne"
        self._peers, self._lock = {}, threading.Lock()
        self._stop = threading.Event()
        self.sock = None
        self.manual = set()

    def snapshot(self):
        with self._lock: return dict(self._peers)

    def _notify(self):
        self.callback(self.snapshot())

    def start(self):
        if self.sock: return
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.bind((self.host, self.udp_port))
            sock.settimeout(.5)
        except Exception:
            sock.close()
            raise
        self.sock = sock
        self.udp_port = sock.getsockname()[1]
        self._stop.clear()
        self.threads = [threading.Thread(target=f, daemon=True) for f in (self._listen, self._announce)]
        for t in self.threads: t.start()

    def _payload(self, kind):
        return envelope(kind, node=self.node_id, name=self.name, tcp_port=self.tcp_port,
                        audio_port=self.audio_port, status=self.status)

    def _send(self, kind, destination):
        if not self.sock: return
        token = self.cipher.encrypt(encode(self._payload(kind)))
        try:
            count = self.sock.sendto(token, destination)
            self.monitor.record("UDP", "TX", kind, destination, count)
        except OSError as exc:
            self.monitor.record("UDP", "ERR", str(exc), destination)

    def _broadcast(self, kind):
        for ip in broadcast_addresses(): self._send(kind, (ip, self.udp_port))
        with self._lock: targets = list(self.manual)
        for dest in targets: self._send(kind, dest)

    def add_manual(self, ip, port=UDP_PORT):
        ip = str(ipaddress.IPv4Address(ip))
        if not 1 <= int(port) <= 65535: raise ValueError("Port invalide")
        dest = (ip, int(port))
        with self._lock: self.manual.add(dest)
        self._send("QUERY", dest)

    def set_status(self, status):
        if status not in ("En ligne", "Occupé", "Invisible"): raise ValueError("Statut invalide")
        if status == "Invisible": self._broadcast("BYE")
        self.status = status
        if status != "Invisible": self._broadcast("HELLO")

    def _announce(self):
        while not self._stop.is_set():
            if self.status != "Invisible": self._broadcast("HELLO")
            with self._lock:
                expired = [k for k,v in self._peers.items() if time.monotonic()-v.last_seen>PEER_TIMEOUT]
                for k in expired: del self._peers[k]
            if expired: self._notify()
            self._stop.wait(BROADCAST_INTERVAL)

    def _listen(self):
        sock = self.sock
        while not self._stop.is_set():
            try: data, addr = sock.recvfrom(4096)
            except socket.timeout: continue
            except OSError: break
            try:
                item = check(decode(self.cipher.decrypt(data, ttl=30)))
                kind, node = item["type"], item.get("node")
                if not valid_id(node) or node == self.node_id: continue
                if kind not in ("HELLO", "BYE", "QUERY"): continue
                self.monitor.record("UDP", "RX", kind, addr, len(data))
                if kind == "BYE":
                    with self._lock: changed = self._peers.pop(node, None) is not None
                    if changed: self._notify()
                    continue
                name = item.get("name")
                tcp, audio = item.get("tcp_port"), item.get("audio_port")
                status = item.get("status")
                if not isinstance(name,str) or not 1<=len(name)<=40: continue
                if not all(type(p) is int and 1<=p<=65535 for p in (tcp,audio)): continue
                if status not in ("En ligne","Occupé","Invisible"): continue
                if status != "Invisible":
                    peer = Peer(node,name,addr[0],tcp,audio,status,time.monotonic())
                    with self._lock:
                        before = self._peers.get(node)
                        self._peers[node] = peer
                    if before is None or (before.name,before.ip,before.tcp_port,before.audio_port,before.status)!=(name,addr[0],tcp,audio,status):
                        self._notify()
                if kind=="QUERY" and self.status!="Invisible": self._send("HELLO",addr)
            except Exception:
                continue

    def stop(self):
        if not self.sock: return
        self._broadcast("BYE")
        self._stop.set()
        self.sock.close()
        for t in self.threads: t.join(timeout=1)
        self.sock = None
        with self._lock: self._peers.clear()
        self._notify()
