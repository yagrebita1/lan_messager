import json
import socket
import threading
import time
import uuid

DISCOVERY_PORT = 55001
BROADCAST_INTERVAL = 3.0   # Envoie une annonce toutes les 3 secondes
PEER_TIMEOUT = 10.0        # Considère un pair hors ligne après 10 secondes sans signal
MAX_NAME_LEN = 40


def _primary_local_ip():
    """IP de l'interface réseau principale (aucun paquet n'est réellement envoyé)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def _get_broadcast_addresses() -> list:
    """Retourne toutes les adresses de broadcast locales (sous-réseaux actifs + 255.255.255.255)."""
    addresses = {"255.255.255.255"}
    ips = set()
    try:
        ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except Exception:
        pass
    primary = _primary_local_ip()
    if primary:
        ips.add(primary)  # couvre le Wi-Fi / point d'accès mobile que gethostbyname_ex oublie parfois
    for ip in ips:
        if not ip.startswith("127."):
            parts = ip.split(".")
            if len(parts) == 4:
                addresses.add(f"{parts[0]}.{parts[1]}.{parts[2]}.255")
    return list(addresses)


class PeerDiscovery:
    """Découverte décentralisée des pairs sur le réseau local via UDP Broadcast.

    Nouveautés :
      - start() / stop() peuvent être rappelés (déconnexion / reconnexion depuis l'interface) ;
      - chaque instance a un node_id unique : deux machines avec le même pseudo ne s'ignorent plus ;
      - update_profile() change le pseudo / le statut à chaud ;
      - set_visible(False) = mode « Invisible » (on écoute, mais on n'annonce plus rien).
    """

    def __init__(
        self,
        username: str,
        tcp_port: int = 55000,
        udp_port: int = DISCOVERY_PORT,
        on_peers_updated=None,
    ):
        self.username = username
        self.tcp_port = tcp_port
        self.udp_port = udp_port
        self.on_peers_updated = on_peers_updated

        self.node_id = uuid.uuid4().hex
        self.status = "En ligne"
        self.visible = True

        # {"Pseudo": {"ip": ..., "tcp_port": ..., "status": ..., "node_id": ..., "last_seen": ts}}
        self._peers = {}
        self._lock = threading.Lock()          # protège _peers
        self._state_lock = threading.Lock()    # protège start/stop
        self._running = False
        self._run_id = 0
        self._stop_evt = threading.Event()

        self._send_sock = None
        self._recv_sock = None

    # ------------------------------------------------------------------
    # Cycle de vie
    # ------------------------------------------------------------------
    def start(self) -> None:
        """Démarre la diffusion UDP, l'écoute UDP et le nettoyage des pairs expirés."""
        with self._state_lock:
            if self._running:
                return

            send_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            send_sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

            recv_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            recv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                recv_sock.bind(("0.0.0.0", self.udp_port))
            except OSError:
                send_sock.close()
                recv_sock.close()
                raise
            recv_sock.settimeout(1.0)

            self._send_sock, self._recv_sock = send_sock, recv_sock
            self._run_id += 1
            run_id = self._run_id
            self._stop_evt = threading.Event()
            self._running = True

            for target, args in (
                (self._broadcast_loop, (run_id, send_sock, self._stop_evt)),
                (self._listen_loop, (run_id, recv_sock)),
                (self._cleanup_loop, (run_id, self._stop_evt)),
            ):
                threading.Thread(target=target, args=args, daemon=True).start()

        print(f"[Discovery] Actif en UDP sur le port {self.udp_port} (Pseudo : {self.username})")

    def stop(self) -> None:
        """Envoie un signal de départ (BYE), ferme les sockets et vide la liste des pairs."""
        with self._state_lock:
            if not self._running:
                return
            self._send_bye(self.username)
            self._running = False
            self._stop_evt.set()
            for sock in (self._send_sock, self._recv_sock):
                if sock:
                    try:
                        sock.close()
                    except OSError:
                        pass
            self._send_sock = self._recv_sock = None

        with self._lock:
            had_peers = bool(self._peers)
            self._peers.clear()
        if had_peers:
            self._notify_ui()
        print("[Discovery] Arrêté")

    def _alive(self, run_id) -> bool:
        return self._running and run_id == self._run_id

    # ------------------------------------------------------------------
    # Profil
    # ------------------------------------------------------------------
    def update_profile(self, username=None, status=None) -> None:
        """Change le pseudo et/ou le statut à chaud. Le statut « Invisible » masque l'appareil."""
        username = (username or "").strip()[:MAX_NAME_LEN]
        if username and username != self.username:
            self._send_bye(self.username)  # les autres retirent immédiatement l'ancien pseudo
            self.username = username
        if status is not None:
            self.status = status
            self.set_visible(status != "Invisible")
        elif self.visible:
            self._announce_now()

    def set_visible(self, visible: bool) -> None:
        if self.visible and not visible:
            self._send_bye(self.username)
        self.visible = visible
        if visible:
            self._announce_now()

    # ------------------------------------------------------------------
    # Accès aux pairs
    # ------------------------------------------------------------------
    def get_online_peers(self) -> dict:
        """Retourne {pseudo: ip}, compatible avec AppWindow.update_online_peers."""
        with self._lock:
            return {name: info["ip"] for name, info in self._peers.items()}

    def get_peers_detail(self) -> dict:
        """Retourne toutes les infos : {pseudo: {ip, tcp_port, status, node_id, last_seen}}."""
        with self._lock:
            return {name: dict(info) for name, info in self._peers.items()}

    def _notify_ui(self) -> None:
        if self.on_peers_updated:
            try:
                self.on_peers_updated(self.get_online_peers())
            except Exception as exc:
                print("[Discovery] callback UI :", exc)

    # ------------------------------------------------------------------
    # Envoi
    # ------------------------------------------------------------------
    def _hello_payload(self) -> bytes:
        return json.dumps(
            {
                "type": "HELLO",
                "node_id": self.node_id,
                "username": self.username,
                "tcp_port": self.tcp_port,
                "status": self.status,
            }
        ).encode("utf-8")

    def _broadcast(self, payload: bytes) -> None:
        sock = self._send_sock
        if sock is None:
            return
        for bcast_ip in _get_broadcast_addresses():
            try:
                sock.sendto(payload, (bcast_ip, self.udp_port))
            except OSError:
                pass

    def _announce_now(self) -> None:
        if self._running and self.visible:
            self._broadcast(self._hello_payload())

    def _send_bye(self, username: str) -> None:
        if self._running:
            self._broadcast(
                json.dumps(
                    {"type": "BYE", "node_id": self.node_id, "username": username}
                ).encode("utf-8")
            )

    def _broadcast_loop(self, run_id, sock, stop_evt) -> None:
        """Annonce périodiquement sa présence (sauf en mode invisible)."""
        while self._alive(run_id):
            if self.visible:
                self._broadcast(self._hello_payload())  # reconstruit à chaque tour : pseudo à jour
            if stop_evt.wait(BROADCAST_INTERVAL):
                break

    # ------------------------------------------------------------------
    # Réception
    # ------------------------------------------------------------------
    def _listen_loop(self, run_id, sock) -> None:
        """Écoute les paquets HELLO/BYE des autres machines du réseau local."""
        while self._alive(run_id):
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break  # socket fermée par stop()

            try:
                msg = json.loads(data.decode("utf-8"))
                if not isinstance(msg, dict):
                    continue
                peer_name = msg.get("username", "")
                if not isinstance(peer_name, str):
                    continue
                peer_name = peer_name.strip()[:MAX_NAME_LEN]
                msg_type = msg.get("type")
                node_id = msg.get("node_id")
                if not peer_name or msg_type not in ("HELLO", "BYE"):
                    continue

                # Ignorer nos propres annonces (node_id ; repli sur le pseudo pour les anciennes versions)
                if node_id == self.node_id:
                    continue
                if node_id is None and peer_name == self.username:
                    continue

                sender_ip = addr[0]
                changed = False
                with self._lock:
                    existing_key = next(
                        (k for k, v in self._peers.items()
                         if node_id and v.get("node_id") == node_id),
                        None,
                    )

                    if msg_type == "HELLO":
                        key = peer_name
                        # Deux machines différentes avec le même pseudo : on les distingue
                        if (
                            key in self._peers
                            and self._peers[key].get("node_id") != node_id
                            and existing_key != key
                        ):
                            key = f"{peer_name} ({sender_ip.split('.')[-1]})"
                        # Pseudo changé par le pair : on retire l'ancienne entrée
                        if existing_key and existing_key != key:
                            del self._peers[existing_key]
                            changed = True

                        status = msg.get("status", "En ligne")
                        tcp_port = msg.get("tcp_port", 55000)
                        prev = self._peers.get(key)
                        if (
                            prev is None
                            or prev["ip"] != sender_ip
                            or prev.get("status") != status
                            or prev.get("tcp_port") != tcp_port
                        ):
                            changed = True
                        self._peers[key] = {
                            "ip": sender_ip,
                            "tcp_port": tcp_port,
                            "status": status,
                            "node_id": node_id,
                            "last_seen": time.time(),
                        }
                    else:  # BYE
                        key = existing_key or (peer_name if peer_name in self._peers else None)
                        if key:
                            del self._peers[key]
                            changed = True

                if changed:
                    self._notify_ui()
            except Exception:
                continue

    def _cleanup_loop(self, run_id, stop_evt) -> None:
        """Supprime automatiquement les contacts silencieux depuis plus de PEER_TIMEOUT secondes."""
        while self._alive(run_id):
            if stop_evt.wait(2.0):
                break
            now = time.time()
            changed = False
            with self._lock:
                expired = [
                    name
                    for name, info in self._peers.items()
                    if (now - info["last_seen"]) > PEER_TIMEOUT
                ]
                for name in expired:
                    del self._peers[name]
                    changed = True

            if changed:
                self._notify_ui()


if __name__ == "__main__":
    pseudo = input("Pseudo pour le test UDP : ").strip() or "Moumine_Ali"
    discovery = PeerDiscovery(
        username=pseudo,
        on_peers_updated=lambda peers: print(f"[Pairs en ligne] {peers}"),
    )
    discovery.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        discovery.stop()
