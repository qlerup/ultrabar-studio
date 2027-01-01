# UltraBar Studio

[![Latest Windows installer downloads](https://raw.githubusercontent.com/qlerup/ultrabar-studio/main/docs/assets/downloads.svg)](https://github.com/qlerup/ultrabar-studio/releases)

<img width="2541" height="861" alt="image" src="https://github.com/user-attachments/assets/2ab39753-689d-447c-9a8f-55cf33a46535" />

<img width="2538" height="1197" alt="image" src="https://github.com/user-attachments/assets/899e67e1-70bd-42a8-b0b1-1819f296e1c6" />

<img width="2551" height="1141" alt="image" src="https://github.com/user-attachments/assets/9eab287b-4ec9-40e5-bb7f-439abccb715f" />


A community-built desktop companion for UltraBar X / CoreBAR. Independent of the official UltraBarX software.

[Download UltraBar Studio for Windows x64 or Ubuntu 24.04 amd64](https://github.com/qlerup/ultrabar-studio/releases/latest)

The Ubuntu desktop preview is a GTK application. Download the .deb and install it with `sudo apt install ./ultrabar-studio_*_amd64.deb`, then open UltraBar Studio from the app menu. In a VM, use Manual connection if discovery cannot see your LAN. Ubuntu supports Bambu and Home Assistant connections through the desktop keyring and reports CPU, memory and mounted-disk usage. Configure integration credentials separately on each computer. Windows-specific PC actions and tray integration still require Windows.

## Get started

1. Install Studio and choose **Connect device**. The setup guide covers first-time CoreBAR setup.
2. Open **Design & actions** to arrange the CoreBAR screen or configure module buttons.
3. Choose **Save draft** to keep your work locally and **Deploy to Core** to review and apply changes to CoreBAR.

- See connected modules, status and saved screen previews.
- Arrange your desk layout around a centered CoreBAR.
- Mix large and small widgets in the CoreBAR preview. Hover over an empty slot and use **+** to split it into four cells. Drag cards into position.
- Choose VivoCube screen pictures and action icons, with verified button registration on Core.
- Review package-update progress and choose Deploy now or Later; pending activation stays visible.
- Drag separate website and PC app widgets onto Core; upload a picture or use the program icon automatically.
- Add live CPU, RAM, GPU and disk widgets where supported.
- Browse the **UltraBarX**, **Studio**, **App Store** and **Other apps & widgets on Core** library groups.
- Save local drafts and backups, and download verified Studio updates in the app. The installer replaces program files and keeps saved data.

Native Studio widgets currently require a root-enabled ARM32 CB01 running LineOS 1.0.8 or 1.0.9, with Studio connected. Small widgets and mixed layouts require LineOS 1.0.9. GPU readings depend on available sensors. Other firmware has not been verified.

## App & Plugin Store

[Build one package for the PC and Core](https://github.com/qlerup/ultrabar-studio/blob/main/docs/PACKAGE-PROGRAMS.md). Apps can supply their settings, PC calculations, layouts, interaction feedback and animation tracks through one Store update.

Install a supported package from **App & Plugin Store**. Widgets appear in the
**App Store** library in Design & actions. Drag a widget into the CoreBAR preview,
configure it and deploy. Supported Core apps can also be placed in **Background
apps**. Native widgets use Studio's shared runtime, with dedicated large and small
presentations where the package supports them.

Developers can submit their own supported apps, widgets and presets so other users can install them through the Store. Keep the source in your own repository, publish a release and submit a Store PR. New packages require maintainer acceptance; eligible updates to registered packages can auto-merge after checks. [Read the submission guide](https://github.com/qlerup/ultrabar-store/blob/main/SUBMIT-A-PACKAGE.md). Use **Install from folder** in Studio to test locally before submitting.

### Available in the Store

<!-- store-catalog:start -->

<table>
<tr><th>Name</th><th>Type</th><th>Version</th><th>Description</th></tr>
<tr><td>Bambu</td><td>Widget</td><td>2.9.0</td><td>Monitor Bambu prints on CoreBAR with live readings, completion and error notifications, and optional screen wake.</td></tr>
<tr><td>Flip Clock HD</td><td>App</td><td>1.2.3</td><td>A fullscreen flip-clock screensaver for Core with photographic faces and a snowy Christmas railway station. Choose a Christmas countdown to 24 or 25 December, or enjoy the theme without a countdown.</td></tr>
<tr><td>Game Helper</td><td>App</td><td>1.1.0</td><td>Browse the guide on Core and optionally detect supported games from Studio. No separate desktop monitor is required.</td></tr>
<tr><td>GitHub Repos</td><td>Widget</td><td>1.4.1</td><td>Track open issues and pull requests across your repositories. Get Core notifications for new issues and PRs. Swipe across pages of five repositories.</td></tr>
<tr><td>Home Assistent Sync</td><td>Widget</td><td>1.2.0</td><td>See and control selected Home Assistant entities with capability-aware light and cover controls.</td></tr>
<tr><td>PC Standby</td><td>App</td><td>1.2.0</td><td>Follow Studio standby and restore Wi-Fi and wireless ADB on the paired Core after a connection loss.</td></tr>
<tr><td>Photo Slideshow</td><td>Widget</td><td>1.1.0</td><td>Stream a photo album to a large or small Core card. Choose a smooth crossfade, slide or instant change. Adjust timing, fit and playback order per card.</td></tr>
<tr><td>Soundboard</td><td>Widget</td><td>1.1.1</td><td>Drag local MP3 and WAV files into named groups. Swipe through pages on Core and follow playback across the active pad. Mix short or long tracks with your microphone. Offers VB-CABLE setup on Windows.</td></tr>
<tr><td>Studio Clock &amp; Date</td><td>Widget</td><td>1.4.1</td><td>A split-flap clock with hinged hour and minute plates, optional seconds and a local date. Available in Large and Small.</td></tr>
<tr><td>Studio Drive Usage</td><td>Widget</td><td>1.4.0</td><td>Show PC drive usage, free space and capacity. Pick a single drive or rotate between drive pages at your chosen interval.</td></tr>
<tr><td>Studio System Monitor</td><td>Widget</td><td>1.4.0</td><td>Compact card shows CPU, RAM or GPU usage. Choose Large or Small and arrange the card in the CoreBAR preview.</td></tr>
<tr><td>Vivo Screen Sync</td><td>App</td><td>1.1.1</td><td>Keep VivoCube screens in sync with Core. Read and edit settings through Studio settings API 1. Requires root ADB and existing approved Studio bridge authorization.</td></tr>
</table>

<!-- store-catalog:end -->

## Windows security warning

Studio's Windows installer and executable are currently not code-signed. Windows may show an **unrecognized app**, **unknown publisher** or **Windows protected your PC** warning because the file or publisher does not have an established reputation. That reputation warning alone does not mean malware has been detected; it is also not a guarantee that software is safe or free of defects. See [Microsoft's SmartScreen explanation](https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation).

Download Studio only from this repository's official [Releases](https://github.com/qlerup/ultrabar-studio/releases). Each release includes the Windows installer, the Ubuntu package, a SHA-256 checksum file and metadata for the in-app updater. Verify the source and decide whether you trust the download before running it.

## Independence and use at your own risk

UltraBar Studio is an independent community project. It is **not developed in collaboration with, affiliated with, endorsed by or supported by the team behind UltraBarX / CoreBAR**. Product names and trademarks belong to their respective owners.

Studio is actively under development and is available for testing. You use Studio and third-party packages **at your own risk**. The software is provided **as is**, without warranties, including warranties of fitness, reliability or compatibility. You are responsible for your device configuration, backups and any changes you deploy.

To the maximum extent permitted by applicable law, the authors and contributors accept no liability for loss of data, device malfunction, damage, interruption or other losses arising from use of Studio or installed packages. This does not exclude rights or liability that cannot lawfully be excluded. See [LICENSE](../LICENSE).

## License

Proprietary source-available software, not open source. You may use unmodified official releases. Modifying, redistributing or building derivative versions requires written permission. See [LICENSE](../LICENSE). Third-party components retain their own licenses.

Bug reports and feedback are welcome in [Issues](https://github.com/qlerup/ultrabar-studio/issues).
