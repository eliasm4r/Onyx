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
- [ ] Soumettre winget (`wingetcreate submit winget/manifests/e/eliasm4r/Onyx/0.3.1`) — à faire par toi
- [ ] **Frère : confirmer la 0.3.1** — encore en 0.3.0 à 18:50 (aucune ligne de mise à jour dans son log). Installée à la main pour tester : attendre une ligne `start 0.3.1` dans son onyx.log et plus aucun `0xc0000374` dans crash.log

## 7. Récupérer les logs à distance
- [ ] Au lancement après une fermeture inattendue : notification « Onyx s'est fermé tout seul » avec un bouton qui copie le rapport (version, onyx.log, crash.log)
- [ ] « Envoyer le rapport » (clic droit + Préférences) : ouvre une issue GitHub pré-remplie avec le rapport (rien n'est envoyé sans que la personne clique sur Créer)

## 8. Cousin : clavier Corsair K65 PLUS Wireless + souris Compx (rapport 0.3.1 du 2026-12-09)
- [ ] **Clavier en double** : le récepteur (`1b1c:2b07`) et le clavier branché en câble (`1b1c:2b11`) donnent deux lignes (« K65 PLUS Wireless » et « CORSAIR K65 PLUS WIRELESS Keyboard »). Fusionner par nom (sans Corsair / Keyboard / Receiver) : garder celle qui a la batterie, sinon celle en câble ; liaison « USB » en câble, pas « Sans fil »
- [ ] **Aucune batterie, « Déconnecté »** : Onyx parle Bragi comme aux casques (`02 cible 02 0f`, rapport n°2, réponse attendue `01 …`). Le K65 PLUS n'a pas de numéro de rapport : d'après OpenLinkHub (`k65plusWdongle.go`, `k65plusWU.go`) il faut écrire `00 09 02 0f` au récepteur (clavier = point 0x09) ou `00 08 02 0f` au clavier en câble, et la batterie est en dixièmes de % aux octets 3-4 de la réponse ; charge : `02 10`. Ses réponses dans le rapport (`00 02 03 …`) collent avec ce format. Ajouter cette variante sans casser les casques
- [ ] Un appareil qui répond mais sans batterie lisible ne doit pas s'afficher « Déconnecté »
- [ ] **Souris pas détectée** : récepteur `373b:1040` « Compx MAD 8K DONGLE » (sans doute une VXE MAD R / MAD R Major), absent de vendors.py. Pages FF02 à FF06, comme les ATK/VXE NearLink (`373b:1216`, page FF05). Ajouter une famille « Compx inconnu » qui essaie Kysona puis NearLink, et ne s'affiche que si l'un répond — **à confirmer chez le cousin** (pas de doc pour ce PID)
