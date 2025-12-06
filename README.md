# whispertool

A voice recording and transcription tool using whisper.cpp.

> **Note**: This tool is primarily for my own use and not designed for general consumption. It may have rough edges and assumes a specific system setup.

## What it does

1. Records audio from a 16kHz-compatible input device
2. Transcribes using whisper.cpp
3. Outputs text to stdout or pipes to a command

## Requirements

- Python >=3.13
- whisper.cpp (`whisper-cli` in PATH)
- whisper.cpp models in `/usr/share/whisper.cpp-model-*/`
- PyAudio

On Arch Linux:
```bash
sudo pacman -S whisper.cpp-vulkan whisper.cpp-model-base.en
```

## Usage

```bash
# Start recording (Ctrl+C to stop)
uv run src/whispertool.py

# Toggle mode
uv run src/whispertool.py --toggle

# Copy to clipboard with notifications
uv run src/whispertool.py --toggle --notify --exec "wl-copy"
```

## License

MIT
