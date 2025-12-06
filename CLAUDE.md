# whispertool - Audio Recording and Transcription Tool

A Python-based voice recording and transcription tool using whisper.cpp for speech-to-text conversion.

## What it does

1. Records audio from the first available 16kHz-compatible input device
2. Transcribes the audio using whisper.cpp models
3. Outputs transcribed text to stdout
4. Supports various workflow integrations through command execution and notifications

## Key Features

- **Multiple recording modes**: Normal, toggle, and stop/cancel operations
- **Command execution**: Pipe transcribed text to any shell command
- **Desktop notifications**: Visual feedback for recording status and results
- **Device selection**: Specify audio input device by ID
- **Model selection**: Choose from different whisper.cpp models (base.en, medium, large-v3-turbo)
- **Lock file management**: Prevents multiple simultaneous recordings
- **Volume normalization**: Automatically adjusts quiet recordings
- **Notification replacement**: Clean notification flow using notify-send replacement IDs

## Technical Implementation

### Audio Recording
- Uses PyAudio for cross-platform audio capture
- Automatically detects and uses 16kHz-compatible input devices
- Implements volume normalization using Python's array module
- Runs recording in separate thread to handle user input (Ctrl+C)

### Transcription
- Integrates with system whisper.cpp binaries (whisper-cli)
- Supports multiple model files stored in `/usr/share/whisper.cpp-model-*/`
- Handles temporary file creation and cleanup
- Graceful fallback for model selection

### Process Management
- Uses lock files to track recording state across processes
- Signal handling (SIGUSR1 for stop, SIGTERM for cancel)
- PID validation to handle stale lock files
- Clean resource management and cleanup

### Command Integration
- Shell command execution with stdin piping
- Proper subprocess handling with timeouts
- Error handling for command execution failures

### Notifications
- Desktop notification support via notify-send
- Notification replacement for clean UX
- Graceful fallback when notifications unavailable

## Usage Patterns

### Basic Recording
```bash
# Start recording
uv run src/whispertool.py

# Stop recording (from another terminal)
uv run src/whispertool.py --end
```

### Toggle Mode
```bash
# First run: starts recording
uv run src/whispertool.py --toggle

# Second run: stops and transcribes
uv run src/whispertool.py --toggle
```

### Integration Examples
```bash
# Copy to clipboard
uv run src/whispertool.py --toggle --exec "wl-copy"

# With notifications
uv run src/whispertool.py --toggle --notify --exec "wl-copy"

# Append to file
uv run src/whispertool.py --exec "cat >> notes.txt"

# Send as notification
uv run src/whispertool.py --exec "notify-send 'Speech:' \"\$(cat)\""
```

## Dependencies

- **Python**: >=3.13
- **pyaudio**: Audio recording interface
- **whisper.cpp**: System-installed whisper binaries and models
- **notify-send**: Desktop notifications (optional)

## File Structure

- Single-file implementation: `src/whispertool.py`
- Self-contained with UV script header for dependency management
- Type hints and error handling throughout
- Modular functions for testing and maintenance

## Error Handling

- Graceful fallback for missing audio devices
- Timeout handling for command execution
- Clean exit on interruption or cancellation
- Proper resource cleanup in all scenarios
- Silent fallback for optional features (notifications)

## Development Notes

- **Check python code with ruff and basedpyright**: Lint and type-check Python scripts using these tools
- Passes both basedpyright (type checking) and ruff (linting)
- Uses proper signal handling for cross-process communication
- Implements volume normalization without external dependencies
- Handles edge cases like stale lock files and process validation
- Clean separation between recording, transcription, and execution phases