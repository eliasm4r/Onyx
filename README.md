<div align="center">

<img src="assets/logo.png" width="140" alt="Onyx icon">

# Onyx

### Every battery you own, one click away in the Windows taskbar

Controllers, headsets, mice, keyboards and earbuds: Onyx finds them on its own and shows their battery in a
small panel with a spinning 3D model of the device.<br>
No account, no driver, no window in your way: one icon next to the clock.

[![Latest release](https://img.shields.io/github/v/release/eliasm4r/Onyx?include_prereleases&style=for-the-badge&label=release&color=8a4dff)](https://github.com/eliasm4r/Onyx/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/eliasm4r/Onyx/total?style=for-the-badge&color=2e7d32)](https://github.com/eliasm4r/Onyx/releases)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078d4?style=for-the-badge)](#requirements)
[![License](https://img.shields.io/badge/license-GPL--3.0-6a3d1b?style=for-the-badge)](LICENSE)
[![Website](https://img.shields.io/badge/website-eliasm4r.github.io%2FOnyx-3ee08f?style=for-the-badge)](https://eliasm4r.github.io/Onyx/)

**[Website](https://eliasm4r.github.io/Onyx/)** ·
**[Download](https://github.com/eliasm4r/Onyx/releases/latest)** ·
**[Install](#install)** ·
**[Supported devices](#supported-devices)** ·
**[FAQ](#faq)** ·
**[Building from source](#building-from-source)**

<br>

<img src="assets/panel.png" width="300" alt="Onyx panel: a DualSense spinning in 3D above the list of devices">

</div>

> [!NOTE]
> **Early version.** Onyx reads PlayStation, Xbox, Switch, Logitech, Razer, HyperX, SteelSeries / Corsair / Logitech G headsets
> and Bluetooth devices today. If one of yours is missing, use **Copy diagnostic report** in the right-click menu and paste it into
> [an issue](https://github.com/eliasm4r/Onyx/issues): support is added device family by device family.

## Highlights

<table>
<tr>
<td width="50%"><b>🔋 Every battery, one click</b><br>Level, charging state and real time left for each device.</td>
<td width="50%"><b>🔍 Finds devices by itself</b><br>Turn one on and it shows up within seconds. No setup.</td>
</tr>
<tr>
<td><b>📌 Percentages in the taskbar</b><br>Pin the devices you want as live numbers next to the clock.</td>
<td><b>🔔 Smart notifications</b><br>Low, empty, charged, connected. Silent during full-screen games.</td>
</tr>
<tr>
<td><b>🎮 Controller tools</b><br>Light bar, player LEDs, rumble, stick test and calibration.</td>
<td><b>🧊 3D view</b><br>A model of each device, in its own colour.</td>
</tr>
<tr>
<td><b>⬆️ Automatic updates</b><br>Installed on launch, or by hand if you prefer.</td>
<td><b>🪶 Light on your PC</b><br>A few milliseconds every 5 seconds. Six languages, light and dark theme.</td>
</tr>
</table>

## Install

1. Download **`Onyx-Windows.exe`** from the [latest release](https://github.com/eliasm4r/Onyx/releases/latest).
2. Put it wherever you like (for example `D:\Onyx`) and double-click it.
3. The welcome panel lists the devices it found. Tick **Start with Windows** if you want it, then press **Done**.

**With Scoop:** `scoop bucket add onyx https://github.com/eliasm4r/Onyx` then `scoop install onyx`. Scoop then handles updates (`scoop update onyx`); Onyx does not update itself.

Onyx now lives next to the clock. If you do not see it, click the **^** arrow and drag the Onyx icon onto the taskbar.

<p align="center"><img src="assets/welcome.png" width="300" alt="Onyx welcome panel"></p>

> [!TIP]
> **Windows says it "protected your PC"?** Onyx is not signed: click *More info*, then *Run anyway*.
>
> **First launch on an older Windows 10?** Onyx needs Microsoft WebView2 (already part of Windows 11) to draw its panel.
> It installs it the first time; this needs an internet connection once.

<details>
<summary><b>Updating to a new version</b></summary>

<br>

When a new version is out, Onyx installs it as it starts, before opening (a small window shows the progress), and also checks every 6 hours while it runs (never during a full-screen game). If the new version does not start, the previous one comes back by itself. To choose when, turn off
**Install updates automatically** in Preferences: the panel then shows **Update available** and **Update now** installs it.

By hand: right-click the Onyx icon, choose **Quit**, replace `Onyx.exe` with the new one and start it again.
Your settings are kept.

</details>

<details>
<summary><b>Where things go, and how to remove them</b></summary>

<br>

| What | Where |
|---|---|
| The program | wherever you put `Onyx.exe` |
| Your settings (preferences, names, colours, lights) | `%APPDATA%\Onyx\settings.json` |
| Start with Windows | registry value `Onyx` in `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` |
| "Already set up" marker | registry key `HKCU\Software\Onyx` |

To remove Onyx: right-click its icon → **Uninstall**. It removes the start with Windows entry, the registry key and your
settings, then quits; delete `Onyx.exe` afterwards.

</details>

### Requirements

- Windows 10 or 11, 64-bit
- Microsoft WebView2 (built into Windows 11; installed automatically otherwise)
- Bluetooth devices: paired in Windows (Onyx reads the battery level Windows already knows)

## Supported devices

| Family | Connection | Level | Charging |
|---|---|---|---|
| PlayStation DualSense (tested), DualSense Edge | USB, Bluetooth | 10 % steps | yes |
| PlayStation DualShock 4 (tested) | USB, Bluetooth, Sony wireless adapter | 10 % steps | yes |
| Xbox controllers | Xbox Wireless, Bluetooth (Windows.Gaming.Input) | exact (4 steps on older setups, through XInput) | yes |
| Nintendo Switch Pro Controller, Joy-Con | USB, Bluetooth | 5 steps | yes |
| HyperX Cloud III S Wireless (tested) | 2.4 GHz dongle | exact | yes |
| SteelSeries, Logitech G, Corsair, Roccat… headsets | 2.4 GHz dongle, via [HeadsetControl](https://github.com/Sapd/HeadsetControl) | exact | yes |
| Corsair wireless headsets, mice, keyboards (HS80, Virtuoso, Dark Core, K65 PLUS (tested)…) | Slipstream / 2.4 GHz receiver | exact | yes |
| Any USB or wireless device that reports its battery the standard HID way | USB, 2.4 GHz | exact | no |
| Other wireless headsets (recognised by their USB or Windows audio name) | 2.4 GHz dongle | shown by name, battery not readable | — |
| Logitech wireless mice, keyboards and G headsets (G Pro X 2, G Pro Wireless, G502 X, G305, MX Master, MX Anywhere, G733, G435…) | Lightspeed / Bolt / Unifying receiver (HID++ 2.0) | exact (headsets: from the battery voltage) | yes |
| SteelSeries Aerox 3 / 5 / 9 Wireless, Prime Wireless, Prime Mini Wireless, Rival 3 Wireless, Rival 650 | 2.4 GHz, USB | 5 % steps (Aerox, Prime), exact (Rival) | yes |
| Razer wireless mice, keyboards, headsets | HyperSpeed dongle | exact | yes |
| Razer BlackShark V2 HyperSpeed | 2.4 GHz dongle, USB cable | exact | yes |
| Razer Nari Ultimate, Barracuda X (first dongle) | 2.4 GHz dongle | exact | yes |
| Glorious Model O / D wireless, Lamzu, WLMouse, Hitscan | 2.4 GHz, USB | exact | yes |
| HyperX Pulsefire Haste, Haste 2, Haste 2 Core / Mini, Dart | 2.4 GHz, USB | exact | yes |
| Redragon, VXE / ATK R1, VXE MAD R / MAD R+ (tested), Attack Shark R11, Pulsar XS-1, G-Wolves, HECATE (Compx receivers) | 2.4 GHz | exact | yes |
| ASUS ROG wireless mice (Keris, Harpe, Gladius, Chakram…), keyboards (Azoth, Falchion, Strix Scope), Pelta / Delta II headsets, Cetra Open | 2.4 GHz, Omni / SpeedNova receiver, USB | exact | yes |
| Attack Shark, Ajazz, MonsGeek, Akko and other mice and keyboards on Rongyuan receivers | 2.4 GHz | exact | no |
| MSI VERSA 300 ELITE, Clutch GM31 | 2.4 GHz, USB | exact | yes |
| BenQ ZOWIE EC-CW | 2.4 GHz, USB | exact | yes |
| VAXEE 4K / 8K, ZYGEN NP-01S V2 | 2.4 GHz, USB | 5 % steps | yes |
| Ninjutso Sora V2, Ten / Ten Air | 2.4 GHz, USB | exact | yes |
| Endgame Gear OP1w 4k, XM2w 4k | 4K dongle | exact | no |
| NZXT Lift Elite | 2.4 GHz, USB | exact | yes |
| Cooler Master MM712, MM731 | 2.4 GHz, USB | exact | yes |
| VXE R1 NearLink | NearLink dongle, USB | exact | yes |
| Pulsar X2 V3, X3, Feinmann F01 | 2.4 GHz, USB | exact | — |
| Finalmouse UltralightX, Starlight X | 2.4 GHz | exact | yes |
| Keychron mice (Ultra-Link 8K, M5, M6, G6 HE, Nape Pro) | 2.4 GHz, USB | exact | yes |
| MCHOSE V3 mice, K7 | 2.4 GHz, USB | exact | yes |
| Darmoshark M3S Pro, WAIZOWL OGM | 2.4 GHz | exact | no |
| AULA F75 and other keyboards on the Compx 2.4 GHz receiver | 2.4 GHz | exact | no |
| HyperX Cloud Alpha Wireless, Cloud Flight, Cloud Stinger Wireless | 2.4 GHz dongle, via HeadsetControl | exact | yes |
| 8BitDo, GameSir, PowerA, Nacon controllers | Bluetooth, 2.4 GHz (Windows.Gaming.Input) | exact | yes |
| Bluetooth headsets, earbuds, mice, keyboards | battery reported by Windows | exact | no |

Devices seen once stay in the list, greyed out, after they are turned off.
Bluetooth devices that are paired but not connected (earbuds in their case, for example) show as disconnected,
not with the last battery level Windows remembers.
Devices marked *tested* have been checked on real hardware. Most other gaming-mouse brands in the table have not been tested yet:
if yours reads wrong, use **Report a problem on GitHub** in the right-click menu.

## FAQ

<details>
<summary><b>My headset or mouse is not in the list.</b></summary>

<br>

Most 2.4 GHz gaming headsets and mice use a protocol specific to their brand. If yours is not listed above,
[open an issue](https://github.com/eliasm4r/Onyx/issues) and paste the diagnostic report (right-click the icon →
**Copy diagnostic report**): it lists every USB device Onyx sees, so support can be added.

Bluetooth devices only show up if Windows itself shows their battery in *Settings → Bluetooth & devices*.

</details>

<details>
<summary><b>Why does my Xbox controller jump between 5, 25, 60 and 100 %?</b></summary>

<br>

Onyx asks Windows for the exact battery level of Xbox controllers. When Windows cannot give it (rare, older drivers),
Onyx falls back to the old XInput reading, which only has four levels (empty, low, medium, full).

</details>

<details>
<summary><b>Does it slow down my games?</b></summary>

<br>

No. While the panel is closed, Onyx wakes up every 5 seconds to read the devices (a few milliseconds) and sleeps the
rest of the time. The 3D view only renders while the panel is open.

</details>

<details>
<summary><b>The icon is hidden behind the ^ arrow.</b></summary>

<br>

On Windows 11 Onyx puts its icon on the taskbar the first time. If Windows still hides it, click **^** and drag the
Onyx icon onto the taskbar, or turn it on in *Settings → Personalisation → Taskbar → Other system tray icons*.

</details>

## Building from source

```powershell
git clone https://github.com/eliasm4r/Onyx
cd Onyx
pip install -r requirements.txt

python battery_tray.py            # run it
python battery_tray.py --demo     # fake devices of every kind, to see every 3D model
python battery_tray.py --test     # self-tests (no window)
python -m PyInstaller Onyx.spec   # build dist\Onyx.exe
```

## Legal

Onyx is free software under the [GPL-3.0](LICENSE). It is not affiliated with Sony, Microsoft, Nintendo, Logitech, Razer, SteelSeries, Corsair, HP/HyperX or any
other brand named here; their names are only used to say which devices work.
Bundled third-party material and its licenses: [NOTICE.txt](NOTICE.txt).
