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

**[Download](https://github.com/eliasm4r/Onyx/releases/latest)** ·
**[Install](#install)** ·
**[Supported devices](#supported-devices)** ·
**[FAQ](#faq)** ·
**[Building from source](#building-from-source)**

<br>

<img src="assets/panel.png" width="300" alt="Onyx panel: a DualSense spinning in 3D above the list of devices">

</div>

> [!NOTE]
> **Early version.** Onyx reads PlayStation, Xbox, Logitech, HyperX and Bluetooth devices today. If one of yours is
> missing, please [open an issue](https://github.com/eliasm4r/Onyx/issues) with its name: support is added device family by device family.

## Highlights

- **One icon, every battery.** Click the icon next to the clock: the panel lists everything Onyx found, with the level,
  whether it is charging, and the time left.
- **A real 3D model** of your device turns above the list. Pick its colour (Midnight Black, Cosmic Red, Starlight Blue…)
  with the dots under the percentage.
- **Finds devices by itself.** Turn on a controller or plug in a headset later: it appears within seconds, no setup.
- **Notifications when it matters:** battery low (20 %), almost empty (10 %), charge finished. Once per charge, never spam.
- **Light on your PC.** Devices are read every 5 seconds (each read takes a few milliseconds); the panel only draws while it is open.
- **Starts with Windows** if you want it to, and stays out of the taskbar's app list.

## Install

1. Download **`Onyx.exe`** from the [latest release](https://github.com/eliasm4r/Onyx/releases/latest).
2. Put it wherever you like (for example `D:\Onyx`) and double-click it.
3. The welcome panel lists the devices it found. Tick **Start with Windows** if you want it, then press **Done**.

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

Right-click the Onyx icon, choose **Quit**, replace `Onyx.exe` with the new one and start it again.
Your settings (device colours, start with Windows) are kept.

</details>

<details>
<summary><b>Where things go, and how to remove them</b></summary>

<br>

| What | Where |
|---|---|
| The program | wherever you put `Onyx.exe` |
| Your settings (device colours) | `%APPDATA%\Onyx\settings.json` |
| Start with Windows | registry value `Onyx` in `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` |
| "Already set up" marker | registry key `HKCU\Software\Onyx` |

To remove Onyx: untick **Start with Windows** in its right-click menu, quit it, then delete `Onyx.exe` and `%APPDATA%\Onyx`.

</details>

### Requirements

- Windows 10 or 11, 64-bit
- Microsoft WebView2 (built into Windows 11; installed automatically otherwise)
- Bluetooth devices: paired in Windows (Onyx reads the battery level Windows already knows)

## Supported devices

| Family | Connection | Level | Charging |
|---|---|---|---|
| PlayStation DualSense, DualSense Edge | USB, Bluetooth | 10 % steps | yes |
| PlayStation DualShock 4 | USB, Bluetooth, Sony wireless adapter | 10 % steps | yes |
| Xbox controllers | Xbox Wireless (XInput) | 4 steps (empty, low, medium, full) | no |
| HyperX Cloud III S Wireless | 2.4 GHz dongle | exact | yes |
| Logitech wireless mice and keyboards | Lightspeed / Unifying receiver (HID++ 2.0) | exact | yes |
| Bluetooth headsets, earbuds, mice, keyboards | battery reported by Windows | exact | no |

Devices seen once stay in the list, greyed out, after they are turned off.

## FAQ

<details>
<summary><b>My headset or mouse is not in the list.</b></summary>

<br>

Most 2.4 GHz gaming headsets and mice use a protocol specific to their brand. If yours is not listed above,
[open an issue](https://github.com/eliasm4r/Onyx/issues) with its exact name. SteelSeries, Corsair, Razer and
Logitech G headsets are planned next.

Bluetooth devices only show up if Windows itself shows their battery in *Settings → Bluetooth & devices*.

</details>

<details>
<summary><b>Why does my Xbox controller jump between 5, 25, 60 and 100 %?</b></summary>

<br>

Windows only reports four levels for Xbox controllers (empty, low, medium, full). Onyx shows the middle of each step.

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

Windows hides new icons by default. Click **^** and drag the Onyx icon onto the taskbar, or turn it on in
*Settings → Personalisation → Taskbar → Other system tray icons*.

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

## Credits

- 3D models from Sketchfab, licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/):
  "Playstation 5 Dualsense" by AHarmlessPotato, "DualShock 4 PlayStation Controller" by shaielwolf,
  "Black XBOX Controller" by CREATRBOI, "Wireless gaming headset with microphone" by NABEEL619,
  "PC wireless mouse" by che_be.
- [three.js](https://threejs.org) (MIT) for the 3D view; [pywebview](https://pywebview.flowrl.com) and
  [pystray](https://github.com/moses-palmer/pystray) for the panel and the icon; [hidapi](https://github.com/libusb/hidapi) to talk to the devices.
- [HeadsetControl](https://github.com/Sapd/HeadsetControl) (GPL-3.0), bundled in `bin/` for the upcoming headset support.
- Report layouts of the PlayStation controllers from the Linux `hid-playstation` driver.
- [Inter](https://rsms.me/inter/) font (OFL).

## Legal

Onyx is free software under the [GPL-3.0](LICENSE). It is not affiliated with Sony, Microsoft, Logitech, HP/HyperX or any
other brand named here; their names are only used to say which devices work.
