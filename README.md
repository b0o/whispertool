# whispertool

A simple, powerful voice recording and transcription tool that uses whisper.cpp for speech-to-text conversion.

## Features

- <¤ **One-command recording** - Start/stop with a single command
- = **Toggle mode** - Press once to start, press again to stop and transcribe
- = **Command integration** - Pipe transcribed text to any shell command
- = **Desktop notifications** - Visual feedback for recording status and results
- <¯ **Device selection** - Choose specific audio input devices
- >à **Multiple models** - Support for different whisper.cpp models
- ¡ **Fast and reliable** - Built on system whisper.cpp binaries

## Quick Start

### Prerequisites

1. **Install whisper.cpp** (Arch Linux):
   ```bash
   sudo pacman -S whisper.cpp-vulkan whisper.cpp-model-base.en
   ```

2. **Install Python dependencies**:
   ```bash
   uv sync
   ```

### Basic Usage

```bash
# Simple recording
uv run src/whispertool.py

# Toggle mode (recommended)
uv run src/whispertool.py --toggle
# Run again to stop and get transcription

# Copy transcription to clipboard
uv run src/whispertool.py --toggle --exec "wl-copy"

# With desktop notifications
uv run src/whispertool.py --toggle --notify --exec "wl-copy"
```

## Command Reference

### Recording Control

| Command | Description |
|---------|-------------|
| `--toggle` | Toggle recording (start if stopped, stop if recording) |
| `--end` | Stop current recording and transcribe |
| `--cancel` | Cancel recording without transcription |

### Integration Options

| Command | Description |
|---------|-------------|
| `--exec "command"` | Execute shell command with transcribed text as stdin |
| `--notify` | Show desktop notifications for status and results |

### Configuration

| Command | Description |
|---------|-------------|
| `--model MODEL` | Whisper model to use (base.en, medium, large-v3-turbo) |
| `--device ID` | Audio input device ID to use |

## Examples

### Clipboard Integration
```bash
# Linux (Wayland)
uv run src/whispertool.py --toggle --exec "wl-copy"

# Linux (X11)  
uv run src/whispertool.py --toggle --exec "xclip -selection clipboard"

# macOS
uv run src/whispertool.py --toggle --exec "pbcopy"
```

### Note Taking
```bash
# Append to a file
uv run src/whispertool.py --exec "cat >> daily-notes.txt"

# Prepend timestamp
uv run src/whispertool.py --exec "echo \"\$(date): \$(cat)\" >> journal.txt"
```

### Notifications
```bash
# Show transcription as notification
uv run src/whispertool.py --exec "notify-send 'Speech:' \"\$(cat)\""

# With status notifications too
uv run src/whispertool.py --notify --exec "notify-send 'Speech:' \"\$(cat)\""
```

### Text Processing
```bash
# Reverse text (for fun)
uv run src/whispertool.py --exec "rev"

# Convert to uppercase
uv run src/whispertool.py --exec "tr '[:lower:]' '[:upper:]'"

# Word count
uv run src/whispertool.py --exec "wc -w"
```

## Workflow Examples

### Voice-to-Text Note Taking
```bash
# Start recording with notifications
uv run src/whispertool.py --toggle --notify

# Speak your notes...

# Stop and append to notes file
uv run src/whispertool.py --toggle --exec "cat >> notes.txt"
```

### Quick Voice Commands
```bash
# Set up an alias for quick clipboard capture
alias voice="uv run /path/to/whispertool/src/whispertool.py --toggle --notify --exec 'wl-copy'"

# Usage: just type 'voice', speak, then 'voice' again
voice
# Speak...
voice
# Text is now in clipboard
```

### Voice Memos
```bash
# Create timestamped voice memo
uv run src/whispertool.py --toggle --exec "echo \"\$(date '+%Y-%m-%d %H:%M'): \$(cat)\" >> voice-memos.txt"
```

## Audio Device Configuration

List available audio devices:
```bash
# The tool will show available devices on first run
uv run src/whispertool.py --device 999  # Invalid device will list all
```

Use specific device:
```bash
uv run src/whispertool.py --device 6 --toggle
```

## Models

Available models (install via package manager):
- `base.en` - Fast, English-only (default)
- `medium` - Better accuracy, slower
- `large-v3-turbo` - Best accuracy, slowest

```bash
uv run src/whispertool.py --model medium --toggle
```

## Troubleshooting

### Audio Issues
- **ALSA warnings**: Usually harmless, the tool will find working devices
- **No audio devices**: Check `pavucontrol` or system audio settings
- **Permission errors**: Ensure user is in `audio` group

### Transcription Issues
- **Empty results**: Speak closer to microphone, check input levels
- **Wrong language**: Use appropriate model (e.g., `base` for multilingual)
- **Quiet audio**: Tool applies automatic volume normalization

### Command Execution Issues
- **Hanging with clipboard tools**: Fixed in current version with timeouts
- **Command not found**: Ensure target command is in PATH
- **Permission errors**: Check command permissions and shell escaping

## Installation

### Arch Linux
```bash
# Install whisper.cpp and models
sudo pacman -S whisper.cpp-vulkan whisper.cpp-model-base.en

# Clone and install
git clone <repository>
cd whispertool
uv sync
```

### Other Systems
1. Install whisper.cpp binaries and place in PATH as `whisper-cli`
2. Install models in `/usr/share/whisper.cpp-model-*/`
3. Install Python dependencies: `uv add pyaudio`

## Contributing

The tool is implemented as a single Python file (`src/whispertool.py`) with:
- Type hints and error handling
- Comprehensive test coverage via real usage
- Clean separation of concerns
- Proper resource management

See `CLAUDE.md` for detailed technical documentation.

## License

MIT License - see LICENSE file for details.