# Onyx : todo

## 1. GitHub
- [x] `git init` + `.gitignore`, `requirements.txt`
- [x] README dans le style AgeOfCalamityRecomp / WondersBeyondRecomp (en-tête, badges, encadrés, FAQ, build, crédits)
- [x] Release avec `Onyx.exe` (v0.1.0, puis v0.2.0)
- [x] Dépôt public (téléchargement et mises à jour accessibles sans compte)
- [x] Maquettes rangées dans `design/`, `BatteryTray.spec` supprimé
- [x] Licences des modèles 3D : tous CC BY 4.0 (auteurs lus dans les .glb), crédités dans le README et `panel.html`

## 2. Avant d'envoyer l'exe à quelqu'un
- [x] Sans internet au 1er lancement : `ensure_webview2()` affiche un message au lieu de planter
- [x] SmartScreen expliqué dans le README
- [x] `upx=False` dans `Onyx.spec`
- [x] Rapport de diagnostic : clic droit → « Copier le rapport » (+ bouton dans les Préférences)
- [x] Désinstaller : clic droit → « Désinstaller » (registre `Run` + `Software\Onyx` + `%APPDATA%\Onyx`)

## 3. Appareils
- [x] N'importe quel casque 2,4 GHz : HeadsetControl inclus dans l'exe, casque inconnu affiché avec son nom et « Batterie non lisible »
- [ ] Manette PS4 : à tester en vrai (USB + Bluetooth + adaptateur) — **bloqué : pas de manette ici**
- [ ] Bluetooth : l'état « en charge » n'est pas lu — **sauté : Windows ne l'expose pas** (seul le % existe)
- [x] Xbox : % exact et état de charge via Windows.Gaming.Input (paquets pywinrt), XInput à 4 niveaux en secours — **à tester avec une vraie manette**
- [x] Switch Pro, Joy-Con (8BitDo en mode Switch passe par le même code)
- [x] Souris / claviers / casques Razer ; SteelSeries et Corsair : casques via HeadsetControl
- [x] Corsair sans fil (HS80, Virtuoso, souris et claviers Slipstream) : protocole Bragi lu directement — **à confirmer sur le HS80 du frère**
- [x] Tout appareil HID qui annonce sa batterie de façon standard (Battery Strength / State of Charge)
- [x] Lumière des manettes : blanc en premier (par défaut), sélecteur de couleur libre aux couleurs du thème
- [x] Souris SteelSeries Aerox 3/5/9, Prime, Prime Mini, Rival 3 Wireless, Rival 650 (commandes de rivalcfg) — **non testé sur matériel**
- [x] Casques Logitech G par la tension (HID++ 0x1F20, courbe de Solaar) — **non testé sur matériel**
- [x] DualShock 4 : modèle 3D blanc par défaut (première couleur)
- [x] Razer BlackShark V2 HyperSpeed (casque de ta pote) : protocole du dongle MediaTek — **à confirmer chez elle**
- [x] Bluetooth : appareil appairé mais pas connecté (AirPods dans leur boîte) affiché « Déconnecté » au lieu du dernier % gardé par Windows — **à confirmer chez ta pote**
- [x] Souris de niche (vendors.py) : Glorious, Lamzu, WLMouse, Hitscan, HyperX Pulsefire, Redragon / VXE / ATK / Attack Shark / Pulsar / G-Wolves (Compx), VXE NearLink, Finalmouse, Keychron, MCHOSE, Pulsar X2 V3, Darmoshark, claviers AULA — **non testé sur matériel**
- [x] Deux manettes du même type : clé = adresse MAC (les couleurs ne s'inversent plus)

## 4. Fonctionnalités
- [x] Raccourci « Onyx » sur le bureau créé au premier lancement (pas recréé si supprimé, suit l'exe s'il est déplacé, retiré à la désinstallation)
- [x] Quitter ferme toujours le processus (sortie forcée après 3 s si une lecture d'appareil bloque)
- [x] Panneau toujours sur l'écran principal
- [x] Autonomie restante réelle (vitesse de décharge observée, retenue pour la fois suivante)
- [x] Temps de charge restant (« pleine dans 40 min »)
- [x] Page Préférences (bouton engrenage + clic droit → Préférences) : démarrage Windows, langue, 4 notifications, seuils, mode jeu, point rouge, animation 3D, lumière selon la batterie, mises à jour, appareils déconnectés
- [x] Mode jeu : pas de notification en plein écran, résumé à la sortie
- [x] Notification à la connexion
- [x] Éteindre une manette Bluetooth
- [x] Le modèle 3D s'éclaire de la couleur de la lumière choisie (lumière colorée dans la scène : le modèle n'a pas de barre LED séparée)
- [x] Masquer / oublier un appareil (masqués listés dans les Préférences, avec « Afficher »)
- [x] Renommer n'importe quel appareil (page réglages de l'appareil, bouton curseurs)
- [x] Réglages des manettes : couleur, LEDs joueur, LED micro, test vibrations, réappliqués à chaque reconnexion
- [x] Réglages des casques via HeadsetControl : sidetone, lumières, veille auto, égaliseur
- [x] Langue : 6 langues, détection Windows, choix sur l'accueil, clic droit → Langue, un seul fichier `ui/i18n.json`
- [x] Icône = logo Onyx + point rouge sous le seuil ; infobulle avec les niveaux
- [x] Icône visible par défaut (Windows 11, `IsPromoted`, une seule fois au premier lancement)
- [x] Mise à jour auto : vérification au lancement, panneau assombri « Mise à jour disponible » → un clic télécharge, remplace l'exe et redémarre
- [x] Barre des tâches en haut / à gauche / 2e écran : le panneau s'ouvre dans le bon coin du bon écran
- [x] Thème clair / sombre / Système (Préférences → Affichage)

## À vérifier sur le PC (non testé en headless)
- Ouvrir le vrai panneau (pywebview) : boutons engrenage / curseurs, pages, menu clic droit
- Lumière / LEDs / vibrations sur une vraie DualSense ; « Éteindre la manette » en Bluetooth
- Mise à jour de bout en bout (à la prochaine release, depuis une 0.2.1)

## 5. Version 0.3.0
- [x] Préférences → Affichage → « Pourcentage dans la barre des tâches » : Non / Une icône (le % de l'appareil choisi remplace le logo, clic = panneau) / Plusieurs icônes (une par appareil coché, clic sans effet). Les réglages d'avant passent en « Plusieurs icônes »
- [x] Bug du panneau ouvert depuis une icône de pourcentage sans focus : réglé, ces icônes n'ouvrent plus le panneau (seule l'icône principale le fait, avec le focus)
- [x] Manette Bluetooth (PS5 / PS4) éteinte après 5 à 60 min sans qu'on touche sticks, gâchettes ou boutons (Préférences → Manettes, « Jamais » par défaut) — **à tester avec une vraie manette**
- [x] « Quoi de neuf » : page affichée une fois à la première ouverture du panneau après un changement de version, dans les 6 langues (clé `news` de `ui/i18n.json`, à réécrire à chaque version)
- [x] Scoop : `bucket/onyx.json` (checkver + autoupdate). winget : manifestes validés dans `winget/manifests/`. Installé par l'un ou l'autre, Onyx ne se met plus à jour lui-même
- [x] Release v0.3.0 publiée (asset `Onyx-Windows.exe`, même fichier que le hash des manifestes)
- [x] Panneau : fermeture immédiate en cliquant ailleurs, plus de clic ignoré pendant 0,4 s après une fermeture (clic sur l'icône reconnu par sa position)
- [x] ~~Soumettre winget 0.3.0~~ : remplacé par la 0.3.1 (section 6)

## 6. Version 0.3.1 : plantages, raccourci, mise à jour
- [x] **Plantage** `0xc0000374` (tas corrompu) : hidapi n'est pas sûr entre fils, `hid_enumerate` / `hid_open_path` libèrent une variable d'erreur globale. Un verrou autour des deux dans devices.py. Reproduit : sans verrou le test plante à chaque fois, avec il passe
- [x] Plantage chez le frère confirmé identique : 9 plantages `0xc0000374`, tous dans `hid.enumerate` (PlayStation, Switch, HyperX), en 0.2.10 et 0.3.0. Corrigé en 0.3.1
- [x] **Raccourci bureau** : créé sans PowerShell (WScript.Shell via .NET, déjà dans l'exe), bureau lu par Windows (SHGetKnownFolderPath, OneDrive compris), drapeau `DesktopShortcut` posé seulement si le .lnk existe. Ceux que l'ancien code a ratés l'ont une fois
- [x] **Mise à jour comme geng-fi** : vérifiée au lancement avant tout (4 s max), carte « Mise à jour d'Onyx 0.3.0 → 0.3.1 » au centre avec barre de progression, puis la nouvelle version s'ouvre seule ; fichier vidé sur disque avant l'échange ; `.old` gardé 30 s ; la nouvelle version attend que l'ancienne relâche le verrou ; chaque étape notée dans onyx.log. Testé de bout en bout (réussite et retour arrière) dans un dossier jetable
- [x] « ça rename pas » chez le frère : `update to 0.2.9 failed: PermissionError` (fichier utilisé par un autre processus, l'antivirus) en 0.2.8. Réglé depuis la 0.2.10 (nouvel essai pendant ~10 s) : son passage 0.2.10 → 0.3.0 a marché
- [x] **Quoi de neuf** refait : carte avec le logo et la version, sections (Nouveau / Mises à jour / Corrigé), puces en cartes, gras, boutons « Notes complètes » et « Compris », 6 langues
- [x] Release v0.3.1, manifestes Scoop et winget 0.3.1
- [x] Soumettre winget 0.3.5 : PR microsoft/winget-pkgs#505429 (2026-12-13), en attente de validation
- [ ] **Frère : confirmer la 0.3.1** — encore en 0.3.0 à 18:50 (aucune ligne de mise à jour dans son log). Installée à la main pour tester : attendre une ligne `start 0.3.1` dans son onyx.log et plus aucun `0xc0000374` dans crash.log

## 7. Récupérer les logs à distance
- [x] Au lancement après un plantage (pile dans crash.log ou erreur fatale dans onyx.log ; pas après Quitter ni un arrêt de Windows) : notification « Onyx s'est fermé tout seul… clic droit → Signaler un problème ». Les notifications Windows de pystray n'ont pas de bouton
- [x] « Signaler un problème sur GitHub » (clic droit + Préférences) : rapport copié et page « nouvelle issue » ouverte, remplie (rapport dans le presse-papiers seulement s'il est trop long pour l'adresse). Rien n'est envoyé sans clic sur Create

## 8. Cousin : clavier Corsair K65 PLUS Wireless + souris Compx (rapport 0.3.1 du 2026-12-09)
- [x] **Clavier en double** : récepteur `2b07` et câble `2b11` fusionnés par nom (sans Corsair / Keyboard / Receiver), la ligne avec batterie gagne
- [x] **K65 PLUS sans batterie** : Bragi sans numéro de rapport (`00 09 02 0f`, 65 octets) ajouté ; claviers et souris l'essaient d'abord, l'autre forme seulement si l'appareil a répondu. Testé sur ses réponses d'erreur `00 02 03` — **à confirmer chez le cousin** (et `open failed` sur `2b11` en câble reste inexpliqué)
- [x] Un appareil qui répond mais sans batterie lisible ne doit pas s'afficher « Déconnecté » (en pratique : fusion, la ligne lisible gagne)
- [x] **Souris VXE MAD R+** (`373b:1040`, 8K) : protocole = la trame Kysona 17 octets déjà gérée (`08 04`, % octet 6, charge octet 7). Ajoutés : MAD R 8K `1040`, 1K `104D`, câble `103F`, R1 SE `10C9` ; sans la commande 03, endormie = tension nulle ; nom « VXE MAD R ». Testé sur une réponse réelle — **à confirmer chez le cousin**
- [x] **Cousin : tester la 0.3.2** (fait en 0.3.4 / 0.3.5) et renvoyer « Copier le rapport » (souris VXE MAD R+ et clavier K65 PLUS, en câble et sans fil)

## 9. Plus d'appareils de niche (2026-12-09)
- [x] Lot 1 : ASUS ROG (souris, claviers, Omni / SpeedNova, Pelta, Delta II, Cetra Open), MSI VERSA 300 ELITE / GM31, ZOWIE EC-CW, VAXEE, Ninjutso Sora V2 / Ten, Endgame Gear 4k, NZXT Lift Elite, Cooler Master MM712 / MM731, récepteurs Rongyuan (Attack Shark, Ajazz, MonsGeek, Akko… 80 récepteurs) ; câble + dongle du même modèle = une ligne
- [x] Lot 2 (protocoles de BatteryHub, GPL-3 comme Onyx) : MCHOSE V9 Turbo / V9 PRO (BLK `291D:385D`), casque VGN OMNISOUND (`55 65 01`), souris VGN / VXE sur récepteur `391D` (trame Kysona), Flydigi Vader 5 Pro / Apex 5, GameSir Super Nova / Tarantula Pro ; déjà lus par HeadsetControl 4.3 : Audeze Maxwell, Sony INZONE, Jabra, BlackShark V2 Pro, ASTRO A50 (ajoutés au README) — **non testé sur matériel**
- [ ] Lot 2 restant : Areson (Redragon M913 / M915) et Fantech XD5 (requête et réponse sur deux collections HID : `scan()` n'en ouvre qu'une) ; Rapoo VT (rapports passifs : il faudrait garder le récepteur ouvert) ; 8BitDo Ultimate 2 (risque de doublon avec Windows.Gaming.Input) ; Turtle Beach Stealth 700 Gen 3 (RACE / CoAP, octets non documentés) ; ZOWIE DW / U2, claviers Keychron (firmware modifié requis), Wobkey : protocole non publié
- [x] Crédits : plus de section dans le README ni de mentions de projets dans le code ; seuls les avis obligatoires (modèles 3D CC BY, HeadsetControl, three.js, Inter) restent dans `NOTICE.txt`, livré avec l'exe
- [x] Sortir la 0.3.2 (lot 1 + K65 PLUS + VXE MAD R+ + section 10) : release, bucket Scoop, manifestes winget

## 10. Audit complet (2026-12-09)
Vérifié OK : `--test` passe ; noms d'appareils (chaînes USB, donc non fiables) toujours échappés dans le panneau ; HeadsetControl lancé sans shell ; site + `/fr/` + `/app/` en ligne (200), aucune erreur console en headless ; release 0.3.1 = hash Scoop = `dist/Onyx.exe`.
- [x] **Réglages perdus (rare)** : `save_settings()` est appelé en même temps par la boucle (`eta` → `rates`) et par les appels du panneau (pywebview lance chaque appel dans son propre fil). Deux écritures dans le même `.tmp` ou un `json.dump` pendant qu'un autre fil modifie le dict → fichier corrompu → au lancement suivant `load_settings` repart de zéro sans rien dire (couleurs, noms, masqués). Fix : un `threading.Lock` autour du dump + replace
- [x] **Désinstaller laisse `%APPDATA%\Onyx`** : `quit_app()` → `log('quit')` recrée le dossier et `onyx.log` juste après le `rmtree` ; et `crash.log` reste ouvert par faulthandler, donc `rmtree` ne peut pas l'effacer. Fix : `faulthandler.disable()` + fermer `_crash_fh` avant le `rmtree`, et `log()` ne fait rien si `settings['_gone']`
- [x] Deux mises à jour en même temps (bouton du panneau + menu clic droit) écrivent le même `Onyx.exe.new` : refuser une 2e installation tant qu'une tourne
- [x] `Panel.pad(k, 'color', v)` accepte n'importe quoi : une valeur qui n'est pas `#rrggbb` fait planter `apply_lights` (`bytes.fromhex`) à chaque tour, le panneau ne se met plus à jour. Valider `#[0-9a-f]{6}` ou `None` côté Python
- [x] Le 2e Onyx lancé (déjà ouvert) écrit `settings.json` avant de voir le verrou : prendre le verrou avant `save_settings()` dans `main()`
- [x] Site : la recherche de compatibilité lit maintenant `compat.json`, tiré du tableau « Supported devices » du README à chaque déploiement (`.github/compat.py`) : ajouter un appareil au README suffit. Il n'avait pas le lot 1 (ASUS ROG, MSI, ZOWIE, VAXEE, Ninjutso, Endgame Gear, NZXT, Cooler Master, Rongyuan), ni VXE MAD R / R1 SE, ni Corsair K65 PLUS
- [x] Site : polices Google Fonts (Sora) chargées depuis Google = IP des visiteurs envoyée à Google (RGPD) ; hébergée dans `docs/fonts/` (licence OFL jointe, NOTICE.txt)
- [x] Rapport de diagnostic : contient les adresses MAC (clés `ps5:<mac>`) et les numéros de série HID. masqués (`anon()` : code court stable par identifiant, nom d'utilisateur Windows aussi). Les noms Bluetooth donnés par l'utilisateur (« AirPods de … ») restent
- Risques connus, pas de code à changer : exe non signé (SmartScreen) ; la mise à jour vérifie le SHA-256 donné par la même API GitHub, donc elle protège d'un téléchargement abîmé mais pas d'un compte GitHub piraté ; les pré-versions sont installées automatiquement chez tout le monde (`pick_release`), ne publier en pré-version que ce qui est prêt

## 11. Liste d'appareils plus courte et dans son ordre (2026-12-09)
Constat : sur un portable avec du Bluetooth, les appareils appairés mais éteints (AirPods, souris, casque…) remplissent la liste. Existe déjà mais caché : Préférences → « Appareils déconnectés » (tout ou rien) et Masquer dans la page réglages (bouton curseurs).
- [x] **Déconnectés repliés** : en bas de la liste, une seule ligne « 3 appareils déconnectés ▸ » qui se déplie au clic (état retenu)  ; l'interrupteur « Appareils déconnectés » des Préférences reste (les cacher complètement)
- [x] **Masquer en un geste** : clic droit sur une ligne → menu « Masquer / Réglages / Oublier » (plus besoin d'ouvrir la page réglages) ; les masqués restent listés dans Préférences avec « Afficher »
- [x] **Glisser-déposer pour l'ordre** : on attrape une ligne et on la déplace (pointer events, pas de bibliothèque), ordre retenu dans `settings['order']` ; les nouveaux appareils vont à la fin ; les déconnectés gardent leur place dans le groupe replié
- [x] Les icônes de pourcentage (mode « plusieurs icônes ») sont créées dans cet ordre ; Windows garde la place de celles déjà affichées

- [x] Panneau jamais plus haut que l'écran (écran « Tester la manette » coupé en haut sur un portable) : fenêtre bornée à la zone de travail, les pages défilent
- [x] Release 0.3.3

## 12. Pote : Razer Nari Ultimate pas détecté (rapport 0.3.2 du 2026-12-09)
- [x] **Cause** : dongle `1532:051a`, seule l'interface 5 est exposée et son nom HID est « Razer Hid Interface » ; aucun lecteur ne le connaissait et le détecteur de casques inconnus cherche des mots (headset, nari…) dans ce nom seulement → rien d'affiché
- [x] **Lecteur Nari Ultimate / Barracuda X (dongle `0536`)** : rapport feature 0xFF de 64 octets sur la page 0xFF00, requête `ff 0a 00 fd 04 12 f1 02 05`, % octet 14, mV octets 12-13, état octet 9 (05 charge, 06 plein) ; cache vide `ff 01 00` = casque éteint ; pas de réponse reconnue = « batterie non lisible » (pas « déconnecté »). Testé sur une trame réelle (Modzeleczek/RazerNariBatteryLevel) — **à confirmer chez le pote**
- [x] **Pour les autres appareils** : nom de la partie audio lu dans le registre Windows (`Enum\USB`, classe Son) ; le détecteur de casques inconnus l'utilise aussi (+ modèles sans fil par nature : Nari, Barracuda, Virtuoso, Maxwell, INZONE H…), et le rapport l'affiche à côté de chaque appareil HID `(audio: …)`
- [ ] **Pote : tester la 0.3.4** et renvoyer le rapport (la section `[sources]` contient les trames `nari …` reçues)

## 13. Cousin : rapport 0.3.4 (2026-12-09)
- [x] **Souris VXE MAD R+ toujours absente** : `read_vendors: disabled (stuck), never finished`. Cause : `_drain()` de vendors.py lisait avec `read(128, 0)`, et avec hidapi 0 = attente infinie ; la 1re lecture sans rapport en attente bloquait tout le lecteur des marques de niche (toutes les souris de vendors.py, pas que VXE). Passé à 1 ms ; le faux appareil des tests refuse maintenant un délai 0 (le test échouait avant le correctif)
- [x] **K65 PLUS** : lu en câble (99 %, en charge) ; le récepteur restait en ligne « déconnecté » (rangée dans le groupe replié, d'où « il n'apparaît pas 2x ») car un scan où le câble ne s'ouvre pas (`open failed`) le gardait sous sa propre clé. Clé Corsair tirée du nom (`corsair:k65pluswireless`), réglages repris de l'ancienne clé (`migrate_key` : nom, couleur, masqué, ordre…)
- [x] **Cousin : 0.3.5 testée, ça marche**

## 14. Version 0.3.6 : couleur de la manette qui tient, lot 2, README (2026-12-13)
Constat : la DualSense / DualShock 4 ne garde aucune couleur en mémoire ; c'est l'appareil connecté qui la règle à chaque fois. `apply_lights()` n'envoie la couleur qu'une fois par connexion (`sent`), donc Steam (Steam Input) la remplace juste après et Onyx ne la renvoie jamais.
- [x] **Sur le PC, avec Steam / un jeu** : lumière, LEDs joueur et LED micro renvoyées à chaque tour (5 s, 2 s panneau ouvert) au lieu d'une fois par connexion ; la vibration n'est pas touchée (son drapeau n'est pas mis) — **à tester sur la vraie manette** : clignotement si Steam renvoie aussi la sienne, ou petit fondu à chaque envoi
- [x] **Téléphone / PS5 / autre PC** : impossible (pas de mémoire pour la lumière, micrologiciel signé par Sony) ; expliqué dans la FAQ du README (souris VXE MAD R+ 8K, clavier K65 PLUS) ; marqués *tested* dans le README / site
- [x] README : « Supported devices » réduit à un paragraphe, tableau complet replié (« Full list ») ; `compat.py` le lit toujours
- [x] Release 0.3.6, Scoop, manifestes winget
- [x] Soumettre winget 0.3.6 : PR microsoft/winget-pkgs#505439 (la #505429 de la 0.3.5 reste ouverte, à fermer)
- [x] Envoi winget automatique : `.github/workflows/winget.yml` soumet chaque nouveau dossier `winget/manifests/.../<version>` poussé sur main — **il faut le secret `WINGET_TOKEN`**
- [ ] **Créer le secret `WINGET_TOKEN`** (sans lui l'envoi winget automatique échoue) : token classic sur https://github.com/settings/tokens/new, seulement `public_repo`, expiration la plus longue, puis `gh secret set WINGET_TOKEN -R eliasm4r/Onyx` et coller le token — à faire par toi
- [ ] Fermer la PR winget 0.3.5 (#505429), remplacée par la #505439 — à faire par toi

## 15. Frère : souris Logitech (récepteur `046d:c547`) absente ou « logi_device 14 % » (rapport 0.3.6 du 2026-12-21)
- [x] **« logi_device 14 % » au lieu de 93 %** : une souris qui se réveille répond en retard, et sa réponse était prise pour celle de la question suivante ; Onyx lisait alors la longueur du nom (14 lettres) comme batterie, et gardait cette erreur jusqu'au redémarrage. Identifiant différent à chaque requête, identité gardée seulement si elle est complète. Reproduit avec une fausse souris (`logi_test`)
- [x] **Souris absente** : chaque index vide du récepteur coûtait 1,5 s, soit 9 s par lecture (« running for 9 s, never finished »). Un seul essai court par index : 1,5 s en tout ; index muets réessayés toutes les 30 s
- [x] Traduction `logi_device` manquante (6 langues)
- [x] **Onyx bloquait l'arrêt de Windows** (`close blocked` puis « previous run ended without Quit ») : la fermeture de session est maintenant acceptée
- [x] Lecteur bloqué plus de 20 s : reprend dès qu'il répond (avant : arrêté jusqu'au redémarrage, dernier % figé à l'écran)
- [x] Souris Razer endormie : relue au tour suivant, plus 5 min d'attente ; canal Corsair muet : 1,2 s au lieu de 5 s ; clé Windows `Run` absente : plus de plantage au premier lancement ; rapport : erreurs non répétées, détail des appareils Logitech
- [ ] **Frère : tester et renvoyer « Copier le rapport »** une minute après le lancement, souris et casque HS80 allumés (dans ce rapport le HS80 `1b1c:0a73` était éteint)
- [x] Release 0.3.7, Scoop, manifestes winget

## 16. Plus d'appareils, lot 3 (2026-12-25)
- [x] **212 appareils décrits par des données** (`rules.json`, 51 protocoles, lus par `rules.py`) : HyperX Cloud II Core / III / Stinger / Flight, JBL Quantum, Razer BlackShark V3 / V3 Pro, Aerox 3 Gen 2, Arctis Nova Pro / GameBuds, souris ATK, ROCCAT Kone Air, claviers Cherry MX 3.0S, manettes GameSir Nova / Cyclone 3… Ajouter un appareil = ajouter une ligne de données — **non testé sur matériel**
- [x] Écartés : `258A:002F` (son rapport 5 sert aussi au mode mise à jour du micrologiciel), claviers 8BitDo Retro 87
- [x] HeadsetControl 4.3.0 -> 4.4.0 (Jabra Evolve3 75, ASTRO A20 X, EPOS H3PRO, Poly Voyager Focus 2, Moondrop GM01 Pro…)
- [x] Logitech : « 0 % » pendant la charge = niveau inconnu, plus « vide » ; modèles qui ne donnent qu'un niveau (plein, bon, bas, critique) lus aussi
- [ ] Suite possible : environ 600 autres règles demandent une écoute permanente, plusieurs canaux ou un port série ; vieilles souris Logitech Unifying (HID++ 1.0)
