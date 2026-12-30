# Démonstration devant le professeur

## Préparation

1. Installer la V2 sur trois PC Windows 11 avec Python et les dépendances ; utiliser la même version du programme.
2. Connecter les PC au même Wi-Fi privé autorisé (sans isolation client), ou switch Ethernet.
3. Autoriser les trois ports uniquement sur le réseau privé. Vérifier les adresses IP avec ipconfig.
4. Saisir trois pseudonymes différents et une même phrase de salle forte communiquée en privé.
5. Brancher un casque avec microphone sur deux PC, vérifier l'autorisation microphone Windows.
6. Couper Internet tout en laissant le réseau local actif. Lancer le programme sur chaque machine.

## Déroulement (8 à 12 minutes)

| Étape | Manipulation | Explication |
|---|---|---|
| 1 | Démarrer A, B, C ; voir les pairs | Datagrammes HELLO et broadcast UDP |
| 2 | Envoyer un message A vers B | TCP, rôle client/serveur, tramage, ACK applicatif |
| 3 | Créer un groupe avec B et C et envoyer | Diffusion par connexions TCP à chaque pair |
| 4 | Envoyer un fichier de 10 Mio, accepter sur B | Blocs 64 Kio, débit, SHA-256 et confirmation distante |
| 5 | Effectuer un RTT depuis la discussion | Délai aller-retour applicatif |
| 6 | Appeler B depuis A, accepter puis parler | Signalisation TCP puis datagrammes audio UDP |
| 7 | Couper le micro, raccrocher | Contrôle audio et fin de session |
| 8 | Ouvrir Network Inspector, sélectionner TCP puis UDP | Événements réels, débit et compteurs audio |
| 9 | Fermer C puis observer sa disparition | BYE et expiration des annonces |
| 10 | Relancer A, rouvrir la conversation | Historique SQLite |

Si Wireshark est installé, saisir le filtre d'affichage tcp.port == 55000 or udp.port == 55001 or udp.port == 55002. Expliquer que le contenu applicatif est chiffré : les en-têtes de transport sont visibles mais non le texte du message.

## Recette avant soutenance

- [ ] L'interface s'ouvre sans erreur sur chaque Windows.
- [ ] Broadcast automatique sur Wi-Fi et, si applicable, Ethernet.
- [ ] Ajout manuel par IP ; deux pseudonymes identiques restent distincts.
- [ ] Message privé, groupe à trois, destinataire hors ligne, historique après relance.
- [ ] Fichier accepté, refusé, interrompu, 10 Mio confirmé SHA-256 ; fichier visible dans downloads.
- [ ] Appel accepté/refusé, voix audible dans les deux sens, micro muet, raccrochage et déconnexion.
- [ ] Inspector affiche les événements et permet l'export CSV.
- [ ] Vérifier mauvais mot de passe de salle et comportement réseau hors ligne.
- [ ] Construire puis vérifier l'EXE V2 sur Windows si nécessaire.

Ne pas annoncer les tests physiques comme réussis tant que ces cases n'ont pas été vérifiées.
