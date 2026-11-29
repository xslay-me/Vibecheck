<p align="center">
  <img src="Milo App Mascot/milo normal body.png" width="140" alt="Milo — VibeCheck's cyber-detective mascot" />
</p>

<h1 align="center">VibeCheck</h1>

<p align="center">
  <em>A minimal frosted-glass desktop companion with Milo the cyber-detective<br>that checks if YouTube Shorts & Instagram Reels are AI-generated or real.</em>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/platform-Windows%2011-0078D4?logo=windows11&logoColor=white" alt="Windows 11" />
  <img src="https://img.shields.io/badge/UI-PyQt6-41CD52?logo=qt&logoColor=white" alt="PyQt6" />
  <img src="https://img.shields.io/badge/AI-Gemini%202.5%20Flash-4285F4?logo=google&logoColor=white" alt="Gemini 2.5 Flash" />
  <img src="https://img.shields.io/badge/license-MIT-blue" alt="License: MIT" />
</p>

---

## Meet Milo 🦊🔍

Milo is your tiny cyber-detective mascot. He watches each reel with you and gives his verdict:

| Standby / Idle | Watching Reel (4.5s) | ✅ Real Verdict | ⚠️ AI Gen Alert |
|:-:|:-:|:-:|:-:|
| <img src="Milo App Mascot/milo normal body.png" width="100" /> | <img src="Milo App Mascot/scanning.png" width="100" /> | <img src="Milo App Mascot/Milo real video reaction.png" width="100" /> | <img src="Milo App Mascot/Milo reacting to AI.png" width="100" /> |
| Milo is on standby, waiting for you to open Shorts or Reels. | Milo watches half the reel across 4 frames with a glowing progress arc. | Milo confirms the video looks like authentic camera footage. | Milo flags temporal or textural AI artifacts he detected. |

---

## Key Features

- **🪟 Frosted-White Glassmorphic Pill UI** — A sleek `256×64px` capsule with pearl-glass gradients, cool-silver rim, high-contrast dark-ink typography, and a smooth status dot indicator. Floats above all windows without cluttering the taskbar.
- **🎯 Context-Aware Window Detection** — Only activates screen watching when the foreground browser process (`chrome.exe`, `msedge.exe`, `opera.exe`, `brave.exe`, `firefox.exe`, etc.) matches short-form video keywords (`shorts`, `reels`, `instagram`, `tiktok`). Switching to your IDE or desktop drops Milo to `Standby` with zero CPU/API usage.
- **🔄 4.5-Second Multi-Frame Temporal Watch** — On each new reel swipe, captures **4 evenly spaced frames** (`0.8s`, `2.0s`, `3.2s`, `4.4s`) with a sky-blue animated progress arc around Milo's avatar, then analyzes all 4 together for temporal motion artifacts.
- **🔒 Single-Scan-Per-Reel Lock** — After delivering a verdict, Milo stays locked on that reel (ignoring loops/replays) until a genuine new swipe occurs or you click Force Re-scan.
- **⚡ Non-Blocking QThread Inference** — Screen capture and AI analysis run on dedicated background threads; the floating pill stays silky-smooth at 60 FPS.
- **🤖 Dual Mode Engine** — Works out of the box in **Mock Mode** (offline demo) or with a free **Google AI Studio API key** for live Gemini 2.5 Flash multi-frame forensics.
- **🔐 Zero Browser Extensions Required** — Works with any browser (Chrome, Edge, Opera GX, Brave, Firefox) using lightweight screen sampling.

---

## Installation & Quick Start

### Option A — Standalone Windows `.exe` (Recommended for Users)

1. Go to [**Releases**](../../releases) and download the latest `VibeCheck.exe`.
2. Place it anywhere on your PC and double-click to run.
3. That's it — Milo appears in your bottom-right corner!

### Option B — Run from Source

```powershell
# 1. Clone the repository
git clone https://github.com/YourUsername/VibeCheck.git
cd VibeCheck

# 2. Run the one-click setup (creates .venv, installs dependencies)
.\setup.bat

# 3. Launch VibeCheck
.\run.bat
```

Or manually:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

---

## How to Enable Live AI Detection

VibeCheck starts in **Mock Mode** by default so you can test the UI immediately. To enable real AI forensic detection:

1. **Get a free API key** at [aistudio.google.com](https://aistudio.google.com/).
2. **Right-click** the VibeCheck pill → **Set Gemini API Key...**
3. **Paste your key** and click OK — VibeCheck automatically switches to Live Mode and saves your key for future sessions.

> [!TIP]
> You can also set the key via the `.env` file or `GEMINI_API_KEY` environment variable.

---

## Controls & Customization

### Mouse Controls

| Action | What It Does |
|--------|-------------|
| **Drag** anywhere on the pill | Reposition the widget on screen |
| **Hover** over the pill | Reveals three mini action buttons |
| **⏸ / ▶** (Pause / Resume) | Temporarily pauses background watching |
| **↻** (Force Re-scan) | Unlocks the current reel and immediately re-watches |
| **×** (Close) | Cleanly exits VibeCheck |
| **Right-click** the pill | Opens the full settings context menu |

### Right-Click Menu Options

- Toggle between **Mock Mode** and **Live Gemini Vision API**
- **Set Gemini API Key...** — password-masked input, auto-saves to `user_config.json`
- **Swipe Sensitivity** — `High` / `Medium` / `Low`
- **Force Re-scan Now**
- **Snap to Bottom-Right**
- **Quit VibeCheck**

### Advanced Configuration (`config.py`)

| Setting | Default | Description |
|---------|---------|-------------|
| `ACTIVE_WINDOW_KEYWORDS` | `("shorts", "reels", "instagram", "tiktok")` | Browser window title keywords that activate watching |
| `WATCH_DURATION_SECONDS` | `4.5` | Duration of the multi-frame watch window per reel |
| `GEMINI_MODEL` | `"gemini-2.5-flash"` | Gemini model used for live forensic analysis |
| `SWIPE_SENSITIVITY_PRESETS` | `high: 11.5, medium: 17.5, low: 25.0` | Pixel-delta thresholds for swipe detection |

---

## Project Structure

```
VibeCheck/
├── main.py                 # App entry point & clean lifecycle wiring
├── config.py               # Settings loader (env → user_config.json → .env → defaults)
├── glass_effects.py        # Translucent window & drop-shadow helpers
├── watcher.py              # Context-aware screen watcher & 4-frame capture
├── detector.py             # QThread AI forensic analyzer (Mock + Gemini Vision)
├── widget.py               # Frosted-white glassmorphic pill UI & Milo avatar
├── Milo App Mascot/        # Milo's 4 state images
│   ├── milo normal body.png
│   ├── scanning.png
│   ├── Milo real video reaction.png
│   └── Milo reacting to AI.png
├── requirements.txt        # Python dependencies
├── setup.bat               # One-click Windows setup
├── run.bat                 # One-click silent launcher
├── build_exe.bat           # PyInstaller standalone build
├── .env.example            # Environment variable template
├── .gitignore
├── LICENSE                 # MIT License
├── CONTRIBUTING.md         # Contributor guide
└── .github/
    └── ISSUE_TEMPLATE/
        ├── bug_report.md
        └── feature_request.md
```

---

## License

[MIT](LICENSE) © 2026 VibeCheck Contributors
