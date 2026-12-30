# Architecture et compétences pédagogiques

## Vue générale

```mermaid
flowchart LR
    GUI[Interface CustomTkinter] --> S[Messenger / service]
    CLI[Terminal CLI] --> S
    S --> D[Découverte UDP]
    S --> T[Transport TCP]
    S --> A[Audio UDP]
    S --> H[(Historique SQLite)]
    D --> M[Network Inspector]
    T --> M
    A --> M
    D <-->|55001 UDP| P[Autre PC V2]
    T <-->|55000 TCP| P
    A <-->|55002 UDP| P
```

Tous les PC exposent les trois ports, sans serveur central. La découverte annonce les ports réels. Une connexion TCP est ouverte pour une requête ; elle se ferme après la réponse. Pour les fichiers, elle reste ouverte pendant la durée du transfert.

| Notion | Mise en pratique |
|---|---|
| Datagramme UDP | socket(AF_INET, SOCK_DGRAM), sendto, recvfrom |
| Broadcast IPv4 | SO_BROADCAST ; adresse calculée via IP et masque |
| Socket TCP | socket(AF_INET, SOCK_STREAM), bind, listen, accept, create_connection |
| Flux TCP | en-tête longueur 4 octets, recv_exact, sendall |
| Protocole réseau applicatif | Types JSON, identifiant, version, ACK |
| Concurrence | Serveur et découverte en threads ; file d'événements vers Tk |
| Fichiers | Lecture par blocs, vérification SHA-256 côté destination |
| Audio temps réel | UDP, PCM 16 kHz, séquences et tampon de gigue |
| Persistance | SQLite, conversations et états |
| Supervision | Horodatage des envois/réceptions, octets, RTT, pertes au playout |

## Modules

- core/protocol.py : sérialisation, bornes de taille et tramage.
- core/crypto_utils.py : Fernet et PBKDF2, SHA-256 des fichiers.
- core/discovery.py : découverte et présence.
- core/transport.py : serveur multiclient, client, demandes/réponses et fichiers.
- core/audio.py : capture/lecture audio, traitement en datagrammes.
- core/service.py : orchestration, état des appels, groupes et historique.
- core/network_monitor.py : métriques des opérations observées.
- storage/database.py : historique et déduplication.
- ui/app_window.py : couche graphique et événements ; aucune opération réseau lourde sur le thread Tk.
- main.py et cli_pc.py : points d'entrée.

## Pourquoi deux protocoles ?

TCP garantit un flux ordonné et retransmet les segments perdus. Il convient aux messages et fichiers, où chaque octet compte. Son ACK transport ne signifie pas que le programme distant a enregistré le message : nous ajoutons un ACK applicatif.

UDP conserve les frontières des datagrammes et ne négocie pas de connexion. Le broadcast découverte se prête à des annonces répétées ; l'audio privilégie une arrivée rapide plutôt que la retransmission tardive. La gigue est compensée par un petit tampon de trois trames et les trames manquantes deviennent du silence.

## Limites

La découverte broadcast est limitée au domaine de diffusion IPv4 et dépend du pare-feu. La détection par IP permet une requête unicast mais ne contourne ni le routage ni l'isolation Wi-Fi. Les groupes utilisent un envoi direct à chaque membre, pas un serveur ni un multicast. Pas de gestion avancée de membership, de synchronisation des messages hors ligne ou de récupération d'un transfert interrompu. Les appels sont seulement 1-à-1 ; l'audio n'a ni suppression d'écho ni codec compressé. Utiliser un casque pour la démonstration. La phrase partagée identifie une salle de confiance, pas un individu.
