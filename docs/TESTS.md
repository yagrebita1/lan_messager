# Recette de développement

Tests exécutés dans un environnement Python 3.12 Linux le 30 décembre 2026, avec sockets réels en boucle locale (127.0.0.1), trois instances et ports éphémères.

Commande : python -m unittest discover -s tests -v

Résultats : 14 tests réussis, aucun échec.

- Tramage TCP, validation des tailles, chiffrement authentifié, rejet de plaintext et secret incorrect.
- Découverte UDP unicast et prise en compte des ports annoncés.
- Messages TCP avec ACK après stockage, déduplication, groupes de trois.
- Transfert de 150 000 octets avec SHA-256 confirmé, refus d'une offre.
- PING/RTT et journal des événements.
- Encodage audio, tampon et gestion d'une trame manquante.
- Datagrammes audio chiffrés par sockets UDP réels.
- Signalisation TCP appel refusé ; appel accepté et transport audio bidirectionnel réel avec un périphérique audio simulé.
- Validation des noms de fichiers.

La compilation syntaxique des fichiers Python a également été vérifiée.

Non validés dans cet environnement : rendu graphique CustomTkinter, périphériques microphone/haut-parleur réels, découverte broadcast sur plusieurs matériels physiques, pare-feu Windows, construction et lancement de l'EXE Windows. La recette de démonstration ci-jointe doit être exécutée pour valider ces points. Le code d'appel utilise sounddevice en exploitation ; le test simule seulement le matériel audio, pas le transport ni la signalisation.
