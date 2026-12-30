# Protocole V2

Les trames sont authentifiées et chiffrées avec Fernet. Une phrase commune dérive une clé 32 octets via PBKDF2-HMAC-SHA256 (600 000 itérations, sel public de domaine constant). Une phrase forte est indispensable ; le sel constant facilite la communication mais ne remplace pas un protocole d'établissement de clés. Le chiffrement est obligatoire, sans solution de repli. UDP applique une fenêtre d'âge Fernet de 30 secondes : les horloges doivent être raisonnablement synchronisées.

## Découverte UDP (55001)

Chaque datagramme est un jeton contenant un objet JSON V2. HELLO comprend node (UUID hex), name, tcp_port, audio_port, status. HELLO toutes les 3 s ; un pair est supprimé après plus de 10 s sans annonce lors du contrôle périodique. BYE annonce un retrait. QUERY est une demande unicast manuelle ; le pair répond HELLO s'il est visible. L'état Invisible masque les annonces, pas l'accessibilité réseau par IP.

## Transport TCP (55000)

En-tête 4 octets non signés big-endian, suivi d'un jeton Fernet de cette longueur (maximum 128 Kio). Le jeton contient un objet JSON UTF-8 ou un bloc binaire. recv_exact boucle jusqu'à réception de tous les octets. L'enveloppe JSON comprend v=2, type, id (32 caractères hex), ts, et, sur une requête, sender, sender_name et target.

| Requête | Réponse |
|---|---|
| CHAT_MESSAGE | ACK ref=id après stockage local |
| PING | ACK avec pong=true |
| CALL_INVITE | ACK avec accepted=true/false |
| CALL_END | ACK après traitement |
| FILE_OFFER | FILE_DECISION avec accepted=true/false |

Un message de groupe transporte group, group_title et members, et est envoyé à chaque membre en TCP. L'état indique combien d'ACK ont été reçus. Le texte d'un message est limité à 16 000 octets UTF-8.

### Fichiers

FILE_OFFER contient filename, size, sha256. Limite 512 Mio. Après acceptation, l'émetteur envoie des blocs binaires chiffrés de 64 Kio maximum. Le récepteur écrit un fichier temporaire, vérifie taille et empreinte puis finalise le fichier et persiste son état. FILE_RESULT confirme l'empreinte ; l'émetteur ne marque pas le transfert confirmé avant réception de ce résultat. Une interruption supprime le fichier temporaire côté réception. L'annulation d'envoi interrompt le flux au prochain point de contrôle ; durant l'attente de l'autorisation elle peut nécessiter le refus ou l'expiration de la demande.

## Audio UDP (55002)

Le flux audio est direct entre les deux pairs. Après acceptation TCP, chacun ouvre son flux microphone/haut-parleur. Avant chiffrement, un datagramme est :

| Champ | Taille |
|---|---:|
| ID d'appel (UUID binaire) | 16 octets |
| Numéro de séquence (big-endian) | 4 octets |
| PCM mono signé 16 bits à 16 kHz, 320 échantillons | 640 octets |

Une trame dure 20 ms ; débit PCM brut 256 kbit/s par direction avant encapsulation. Les datagrammes sont filtrés par adresse/port du pair et ID d'appel, puis déchiffrés. Le tampon réordonne les séquences et produit du silence si une trame manque au moment de lecture. Le mode silencieux transmet du PCM nul. Les métriques audio reçues/manquantes sont des compteurs applicatifs (pas une mesure exhaustive des pertes physiques).

## Network Inspector

Les octets comptés comprennent les jetons chiffrés et en-têtes applicatifs, sans en-têtes TCP/UDP/IP ou Ethernet. Les débits sont calculés sur une fenêtre glissante de 5 s. RTT est la durée d'une requête PING TCP et de son ACK, connexion et traitement compris. Les événements sont limités aux 1200 derniers, exportables en CSV. Wireshark est complémentaire pour observer la couche transport réelle.
