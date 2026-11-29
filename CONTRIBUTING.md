# Contributing to VibeCheck

Thanks for your interest in contributing! Here's everything you need to get started.

## Project Layout

```
E:\VibeCheck\
├── main.py              # App entry point & lifecycle wiring
├── config.py            # Settings, paths, .env / user_config.json loader
├── glass_effects.py     # Translucent window & drop-shadow helpers
├── watcher.py           # Context-aware screen watcher & multi-frame capture
├── detector.py          # QThread AI forensic analyzer (Mock + Gemini Vision)
├── widget.py            # Frosted-white glassmorphic pill UI & Milo avatar
├── Milo App Mascot/     # Milo's 4 state images (idle, scanning, real, ai)
├── requirements.txt     # Python dependencies
├── setup.bat            # One-click Windows setup script
├── run.bat              # One-click Windows launcher
└── build_exe.bat        # Optional PyInstaller standalone build
```

## Development Setup

1. Clone the repo and run `setup.bat`, or manually:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. Run from source:
   ```powershell
   python main.py
   ```

## Code Quality Checks

Before submitting a PR, verify that all modules compile cleanly:

```powershell
.\.venv\Scripts\python.exe -m py_compile config.py glass_effects.py watcher.py detector.py widget.py main.py
```

## Pull Request Guidelines

- **One feature / fix per PR.** Keep changes focused.
- **Test on Windows 11** — the DWM translucency and `ctypes` foreground window APIs are Windows-specific.
- **No hardcoded secrets.** API keys go in `.env` or `user_config.json` (both git-ignored).
- **Keep Milo's assets intact.** Don't modify or remove images in `Milo App Mascot/` without discussion.
- **Follow existing code style.** Type hints, `from __future__ import annotations`, docstrings on public methods.

## Reporting Issues

Use the GitHub Issue templates:
- **Bug Report** — for crashes, visual glitches, or false detections.
- **Feature Request** — for new ideas and enhancements.

## License

By contributing, you agree that your contributions will be licensed under the [MIT License](LICENSE).
