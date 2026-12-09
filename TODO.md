# Onyx : todo

## 1. GitHub (prévu)
- [ ] `git init` + `.gitignore` (`build/`, `dist/`, `__pycache__/`, `*.exe`)
- [ ] `requirements.txt` : pystray, pywebview, hidapi, pillow, pyinstaller
- [ ] README **dans le style de AgeOfCalamityRecomp / WondersBeyondRecomp** (github.com/eliasm4r) :
  - en-tête centré : logo, titre, sous-titre en une phrase, badges `for-the-badge` (release, downloads, platform, licence, Discord), barre de liens (Download · Install · FAQ · Changelog · Discord)
  - encadrés `> [!NOTE]` / `> [!TIP]` (ex. SmartScreen : *Informations complémentaires → Exécuter quand même*)
  - sections : Highlights, Install (+ `<details>` « Mettre à jour » et « Où vont les fichiers / désinstaller » avec tableau), Appareils supportés (tableau), FAQ en `<details>`, Building from source, Credits (modèles 3D, HeadsetControl), Legal
  - contenu : lancer (`python battery_tray.py`, `--demo`, `--test`) et builder (`pyinstaller Onyx.spec`)
  - captures du panneau (à faire avec `--demo`)
- [ ] Release GitHub avec `Onyx.exe` en téléchargement (pour ta pote)
- [ ] Ranger les maquettes (`logos*.html`, `preview.html`) dans `design/` ou les supprimer ; supprimer `BatteryTray.spec` (ancien nom)
- [ ] Vérifier les licences des modèles 3D Sketchfab (`ui/models/*.glb`) avant de les publier : crédits dans le README

## 2. Avant d'envoyer l'exe à quelqu'un
- [ ] **Bug** : sans internet au 1er lancement, `ensure_webview2()` plante (téléchargement sans try/except)
- [ ] Windows SmartScreen va bloquer l'exe non signé : expliquer « Informations complémentaires → Exécuter quand même » dans le README
- [ ] Antivirus : PyInstaller + UPX = faux positifs fréquents → passer `upx=False` dans `Onyx.spec`
- [ ] Rapport de diagnostic : `devices.LOG` garde les erreurs mais rien ne les affiche → menu « Copier le rapport » (appareils HID vus + erreurs) pour que ta pote t'envoie ce qui n'est pas détecté
- [ ] Désinstaller : menu qui retire les clés registre (`Run`, `Software\Onyx`) et `%APPDATA%\Onyx`

## 3. Appareils
- [ ] **Détecter n'importe quel casque 2,4 GHz / USB avec son nom** (aujourd'hui : seul le HyperX Cloud III S)
  - nom : déjà donné par Windows pour tout appareil USB (`product_string` de `hid.enumerate`)
  - batterie : intégrer HeadsetControl (open source, couvre SteelSeries, Logitech G, Corsair, HyperX, Roccat…) en plus du code HyperX actuel
    - déjà téléchargé : `bin/headsetcontrol.exe` (v4.3.0) + `bin/HEADSETCONTROL-LICENSE.txt` (GPL-3 : garder la licence + lien du code source dans le README)
    - appel : `headsetcontrol.exe -b -o json` → `devices[].device` (nom), `battery.status` (AVAILABLE / CHARGING / UNAVAILABLE), `battery.level`, `battery.time_to_empty_min`
    - le Cloud III S n'est pas dans HeadsetControl : garder notre code HyperX, éviter les doublons
    - à ajouter dans `Onyx.spec` pour qu'il soit inclus dans l'exe
  - en dernier recours : lire l'usage HID standard « Battery Strength » (rare mais gratuit)
  - casque branché mais batterie illisible → l'afficher quand même avec son nom et « batterie non lisible » + rapport de diagnostic
- [ ] Manette PS4 : à tester en vrai (USB + Bluetooth + adaptateur sans fil)
- [ ] Bluetooth et Xbox : l'état « en charge » n'est jamais lu (toujours `False`)
- [ ] Xbox : XInput ne donne que 4 niveaux → pourcentage approximatif ; voir si l'API Windows.Gaming.Input donne mieux
- [ ] Manettes Switch Pro, Joy-Con et 8BitDo (batterie lisible en HID)
- [ ] Souris Razer, SteelSeries et Corsair (protocole propre à chaque marque)
- [ ] Deux manettes du même type : la clé est l'index (`ps5:0`, `ps5:1`) → les couleurs peuvent s'inverser si l'ordre change

## 4. Fonctionnalités
- [ ] Autonomie restante réelle : aujourd'hui c'est une constante (7 h PS5, 6 h PS4, 30 h Xbox, 120 h casque) → la calculer depuis la vitesse de décharge observée
- [ ] Temps de charge restant : « pleine dans 40 min » (calculé depuis la vitesse de charge observée)
- [ ] **Page Préférences** (dans le panneau + clic droit sur l'icône → Préférences), chaque option activable / désactivable :
  - lancer avec Windows
  - langue
  - notifications : batterie faible, batterie critique, charge terminée, appareil connecté
  - seuils d'alerte (20 % / 10 % par défaut)
  - mode jeu (pas de notifs en plein écran)
  - point rouge sur l'icône
  - modèle 3D animé (rotation) on/off
  - lumière de la manette qui suit la batterie
  - mise à jour automatique
  - afficher les appareils déconnectés (grisés) ou les cacher
- [ ] Mode jeu : pas de notifications quand un jeu est en plein écran, résumé à la sortie du jeu
- [ ] Notification à la connexion : « DualSense connectée, 64 % »
- [ ] Éteindre une manette Bluetooth depuis Onyx (pour économiser sa batterie)
- [ ] Modèle 3D qui reprend la couleur de la lumière choisie pour la vraie manette (la barre LED du modèle s'allume de la même couleur)
- [ ] Masquer / oublier un appareil
- [ ] **Renommer n'importe quel appareil** (ex. « Manette DualSense » → « Manette d'Elias ») et surtout quand le nom n'est pas trouvé (ex. « Appareil Bluetooth ») : taper le nom dans le panneau ; sauvegardé dans les réglages
- [ ] **Réglages des manettes depuis Onyx** :
  - DualSense : couleur de la lumière (barre LED), LEDs joueur, LED du micro, test des vibrations
  - DualShock 4 : couleur de la barre lumineuse
  - possible en USB et Bluetooth (rapport HID de sortie ; en Bluetooth il faut un CRC)
  - la couleur choisie se remet à chaque reconnexion → Onyx doit la réappliquer
  - option : barre LED qui suit la batterie (vert → orange → rouge)
  - limite : Steam ou DS4Windows peuvent écraser la couleur ; Xbox : rien de réglable via XInput (seulement vibrations)
- [ ] **Réglages des casques via HeadsetControl** (selon le modèle) : sidetone (s'entendre parler), lumières, mise en veille auto, égaliseur
- [ ] **Langue** :
  - détection automatique de la langue de Windows
  - choix de la langue sur la page d'accueil (celle au milieu de l'écran)
  - modifiable ensuite par clic droit sur l'icône → Langue
  - langues : français, anglais, espagnol, allemand, italien, portugais
  - textes de l'interface, du menu et des notifications dans un seul fichier de traductions
- [ ] **Icône de la barre des tâches = logo Onyx** (plus la batterie) ; garder juste un point rouge quand un appareil est sous 20 %
- [ ] **Icône visible par défaut dans la barre des tâches** (pas cachée dans la flèche ^) : Windows 11 le permet via le registre (`NotifyIconSettings` → `IsPromoted`) ; seulement au 1er lancement, pour respecter le choix de l'utilisateur ensuite
- [ ] Mise à jour auto : vérifier la dernière release GitHub au lancement
- [ ] Barre des tâches en haut / à gauche ou sur un 2e écran : le panneau se place toujours en bas à droite de l'écran principal
- [ ] (idée) Thème clair
