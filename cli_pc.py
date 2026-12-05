import os
from core.discovery import PeerDiscovery, DISCOVERY_PORT
from core.transport import TransportServer, TransportClient, DEFAULT_TCP_PORT

PSEUDO = "PC_Yagrebita"
DOSSIER_RECEPTION = os.path.abspath("receptions_cli")
os.makedirs(DOSSIER_RECEPTION, exist_ok=True)

pairs_detectes = {}


def on_peers(peers):
    pairs_detectes.clear()
    pairs_detectes.update(peers)
    print(f"\n[Réseau] Pairs détectés : {pairs_detectes}")
    print("Choix > ", end="", flush=True)


def choisir_cible():
    if not pairs_detectes:
        cible_ip = input("Aucun pair UDP détecté. Entrez l'IP cible : ").strip()
        cible_nom = input("Nom/pseudo de la cible (ex: Moumine_PC) : ").strip() or "Pair_Distant"
        return cible_nom, cible_ip

    liste_pairs = list(pairs_detectes.items())
    if len(liste_pairs) == 1:
        return liste_pairs[0]

    print("Pairs disponibles :")
    for idx, (nom, ip) in enumerate(liste_pairs, start=1):
        print(f"  {idx}. {nom} ({ip})")
    sel = input("Numéro du pair cible (Entrée = 1) : ").strip()
    if sel.isdigit() and 1 <= int(sel) <= len(liste_pairs):
        return liste_pairs[int(sel) - 1]
    return liste_pairs[0]


def nettoyer_chemin(chemin_brut: str) -> str:
    return chemin_brut.strip().strip('"').strip("'")


try:
    server = TransportServer(port=DEFAULT_TCP_PORT, download_dir=DOSSIER_RECEPTION)
except TypeError:
    server = TransportServer(port=DEFAULT_TCP_PORT)
    server.download_dir = DOSSIER_RECEPTION

server.start()

discovery = PeerDiscovery(
    username=PSEUDO,
    tcp_port=DEFAULT_TCP_PORT,
    udp_port=DISCOVERY_PORT,
    on_peers_updated=on_peers,
)
discovery.start()

client = TransportClient(sender_name=PSEUDO, port=DEFAULT_TCP_PORT)

print(f"=== {PSEUDO} actif | Réception : {DOSSIER_RECEPTION} ===")
print("1: Envoyer un message | 2: Envoyer un fichier | 3: Quitter")

try:
    while True:
        choix = input("\nChoix > ").strip()

        if choix == "1":
            cible_nom, cible_ip = choisir_cible()
            if not cible_ip:
                print("[!] IP invalide.")
                continue
            msg = input(f"Message pour {cible_nom} ({cible_ip}) : ")
            if client.send_message(cible_ip, msg, recipient=cible_nom):
                print("✔ Message envoyé !")
            else:
                print("[!] Échec de l'envoi du message.")

        elif choix == "2":
            cible_nom, cible_ip = choisir_cible()
            if not cible_ip:
                print("[!] IP invalide.")
                continue
            chemin_brut = input("Collez le chemin du fichier : ")
            chemin = nettoyer_chemin(chemin_brut)
            if not os.path.isfile(chemin):
                print(f"[!] Fichier introuvable : {chemin}")
                continue
            res = client.send_file(cible_ip, chemin, recipient=cible_nom)
            if isinstance(res, dict) and res.get("success"):
                sha = res.get("sha256", "N/A")
                print(f"✔ Fichier envoyé ! SHA-256 : {sha}")
            else:
                print(f"[!] Échec de l'envoi du fichier : {res}")

        elif choix == "3":
            break

        else:
            print("[!] Choix invalide : tapez 1, 2 ou 3.")

finally:
    discovery.stop()
    server.stop()
    print("Arrêt propre effectué.")
