# LAN Messenger V2

Messagerie et collaboration pair-à-pair sur réseau local, conçues comme projet de programmation réseau. Chaque PC joue les rôles de client et de serveur. Aucun serveur distant, compte cloud ou Internet n'est nécessaire pendant l'utilisation.

**Branche de développement : develop-v2.** La V1 CLI reste sur main. La V2 utilise un nouveau protocole ; les exécutables V1 ne sont pas compatibles.

## Fonctionnalités

- Découverte UDP broadcast, présence HELLO/BYE, ajout manuel par IPv4, ports annoncés.
- Interface desktop CustomTkinter : conversations, contacts/groupes, notifications, transferts, appels, diagnostic.
- Messagerie TCP privée et de groupe (diffusion par connexions directes), ACK applicatif, déduplication, historique SQLite local.
- Fichiers TCP en blocs de 64 Kio ; autorisation, progression, débit, temps restant, annulation de l'envoi, résultat SHA-256 confirmé par le destinataire.
- Appels 1-à-1 : signalisation TCP, audio PCM 16 kHz mono via UDP chiffré, séquence, tampon de gigue, micro muet et raccrochage.
- Network Inspector : événements applicatifs observés, octets, débit moyen sur 5 secondes, RTT aller-retour applicatif et trames audio reçues/manquantes, export CSV.
- Chiffrement authentifié Fernet avec clé dérivée d'une phrase de salle ; aucun XOR ni secret par défaut dans le nouveau code.

## Installer sur Windows 11

Utiliser Python 3.12 de préférence. Dans PowerShell, depuis le dossier du dépôt :

```powershell
git switch develop-v2
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Si vous n'avez pas encore le dépôt :
```powershell
git clone -b develop-v2 https://github.com/yagrebita1/lan_messager.git
cd lan_messager
```

Saisir un pseudonyme différent par PC et **la même phrase de salle privée** (minimum 8 caractères, 16 ou plus fortement conseillé). Elle n'est pas enregistrée. Autoriser Python ou l'exécutable sur le profil réseau **Privé uniquement** si le pare-feu Windows le demande. Ne pas désactiver globalement le pare-feu.

Ports par défaut : TCP 55000 (messages, fichiers, signalisation), UDP 55001 (découverte), UDP 55002 (audio). Si le Wi-Fi isole ses clients, choisir un autre réseau local autorisé. En cas de broadcast bloqué, Ajouter par IP permet la découverte unicast si les pairs sont joignables.

La connexion Internet peut être coupée après l'installation des dépendances. Pour installer hors ligne sur une autre machine Windows de même architecture/version Python, préparer le dossier de wheels sur une machine connectée :

```powershell
.\.venv\Scripts\python.exe -m pip download -r requirements.txt -d wheels-v2
.\.venv\Scripts\python.exe -m pip install --no-index --find-links wheels-v2 -r requirements.txt
```

Les wheels historiques du dépôt ne suffisent pas à installer la V2. Ne pas distribuer l'ancien EXE V1 comme V2.

### Android / Termux (CLI uniquement)

Sur Termux, installer `pkg install python python-cryptography`, puis lancer `python cli_pc.py` depuis la branche develop-v2. Ne pas installer psutil avec pip sur Android : la découverte utilise le broadcast limité si ce module est absent. Si le réseau ou Android bloque le broadcast, utiliser `ip ADRESSE_IP` dans la CLI. L'audio et l'interface CustomTkinter ne sont pas validés sur Android.

### Version CLI et tests

```powershell
.\.venv\Scripts\python.exe cli_pc.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

La CLI et l'interface graphique partagent le même moteur et les mêmes ports : ne pas les lancer simultanément sur un seul PC avec les ports par défaut. Pour plusieurs profils de test, utiliser --data-dir et des ports distincts ; pour la découverte manuelle entre ports non standards en test, utiliser l'API de découverte. Les tests automatisés créent eux-mêmes trois instances sur des ports éphémères.

### Construire l'EXE sous Windows

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

Le script installe les dépendances et PyInstaller dans .venv puis génère dist/Messager_LAN.exe. Le binaire doit être construit et vérifié sur Windows avant distribution.

## Données et sécurité

L'identifiant de profil et l'historique local sont conservés dans %USERPROFILE%/.lan_messenger_v2, ainsi que les fichiers reçus. Le paramètre --data-dir permet de choisir un autre dossier. La base SQLite et les fichiers reçus ne sont pas chiffrés au repos. Les messages hors ligne ne sont pas mis en file pour une distribution ultérieure ; les échecs ou distributions partielles apparaissent dans l'historique.

Fernet protège les données en transit et détecte les altérations ; le partage de la phrase authentifie l'appartenance à la salle, **pas l'identité individuelle**. Toute personne connaissant cette phrase peut imiter un pair. Pas de confidentialité vis-à-vis des autres détenteurs de la phrase ni de garantie anti-rejeu générale ; les messages texte sont dédupliqués par ID. Utiliser un réseau local de confiance et une phrase unique, forte et communiquée hors bande. L'adresse réseau réelle des appareils reste visible.

## Documentation

- [Architecture et explication pédagogique](docs/architecture.md)
- [Protocole applicatif](docs/protocol.md)
- [Scénario de présentation et recette Windows](docs/DEMO.md)
- [Résultats des tests de développement](docs/TESTS.md)

Le mode ingénieur n'est pas un sniffer : ses journaux proviennent des opérations réelles des sockets de l'application. Les paquets et flags TCP de bas niveau peuvent être observés séparément dans Wireshark.
