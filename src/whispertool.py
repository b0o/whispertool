#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = [
#     "pyaudio>=0.2.14",
#     "tomli-w>=1.0.0",
# ]
# ///
# pyright: basic
import argparse
import logging
import os
import signal
import sys
import tempfile
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from pathlib import Path

import subprocess
import pyaudio
import tomllib
import tomli_w

# Set up logging
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s - PID:%(process)d - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler("/tmp/whispertool.log"),
        logging.StreamHandler(sys.stderr),
    ],
)
logger = logging.getLogger("whispertool")

# Lock file path for recording state management
LOCK_FILE_PATH = Path("/tmp/whispertool.lock")


def is_recording_in_progress():
    """Check if recording is currently in progress."""
    if not LOCK_FILE_PATH.exists():
        return False

    try:
        pid = int(LOCK_FILE_PATH.read_text().strip())
        # Check if process exists by sending signal 0 (no-op)
        os.kill(pid, 0)
        logger.debug(f"Recording in progress with PID {pid}")
        return True
    except (ProcessLookupError, ValueError, OSError):
        logger.debug("Removing stale lock file")
        LOCK_FILE_PATH.unlink()
        return False


def stop_recording_process():
    """Stop recording process by sending SIGUSR1 signal."""
    if not LOCK_FILE_PATH.exists():
        logger.warning("No lock file found, no recording in progress")
        print("No recording in progress", file=sys.stderr)
        return False

    try:
        pid = int(LOCK_FILE_PATH.read_text().strip())
        logger.debug(f"Sending SIGUSR1 to PID {pid}")
        os.kill(pid, signal.SIGUSR1)

        # Wait for the process to finish and clean up
        logger.debug("Waiting for process to finish")
        time.sleep(1)
        if LOCK_FILE_PATH.exists():
            logger.debug("Removing lock file")
            LOCK_FILE_PATH.unlink()
        return True
    except (ProcessLookupError, ValueError) as e:
        logger.error(f"Error stopping recording: {e}")
        print(f"Error stopping recording: {e}", file=sys.stderr)
        if LOCK_FILE_PATH.exists():
            LOCK_FILE_PATH.unlink()
        return False


def cancel_recording_process():
    """Cancel recording process by sending SIGTERM signal."""
    if not LOCK_FILE_PATH.exists():
        logger.warning("No lock file found, no recording in progress")
        print("No recording in progress", file=sys.stderr)
        return False

    try:
        pid = int(LOCK_FILE_PATH.read_text().strip())
        logger.debug(f"Sending SIGTERM to PID {pid}")
        os.kill(pid, signal.SIGTERM)

        # Wait for the process to terminate and clean up
        logger.debug("Waiting for process to terminate")
        time.sleep(1)
        if LOCK_FILE_PATH.exists():
            logger.debug("Removing lock file")
            LOCK_FILE_PATH.unlink()
        return True
    except (ProcessLookupError, ValueError) as e:
        logger.error(f"Error canceling recording: {e}")
        print(f"Error canceling recording: {e}", file=sys.stderr)
        if LOCK_FILE_PATH.exists():
            LOCK_FILE_PATH.unlink()
        return False


def get_config_dir():
    """Get XDG config directory for whispertool."""
    xdg_config_home = os.environ.get("XDG_CONFIG_HOME")
    if xdg_config_home:
        return Path(xdg_config_home) / "whispertool"
    else:
        return Path.home() / ".config" / "whispertool"


def get_default_config():
    """Get default configuration values."""
    return {
        "whisper": {
            "model": "base.en",
            "beam_size": 5,
            "best_of": 5,
            "temperature": 0.0,
            "temperature_inc": 0.2,
            "max_context": 64,
            "entropy_thold": 2.4,
            "prompt": "software development programming technical coding computer science API database JSON Python JavaScript TypeScript React Node.js Docker Kubernetes Git GitHub",
        },
        "audio": {"chunk_size": 4096},
        "notifications": {"enabled": False},
    }


def load_config():
    """Load configuration from XDG config directory."""
    config_dir = get_config_dir()
    config_file = config_dir / "config.toml"
    config = get_default_config()

    if config_file.exists():
        try:
            logger.info(f"Loading config from {config_file}")
            with open(config_file, "rb") as f:
                user_config = tomllib.load(f)

            def merge_config(default, user):
                for key, value in user.items():
                    if (
                        key in default
                        and isinstance(default[key], dict)
                        and isinstance(value, dict)
                    ):
                        merge_config(default[key], value)
                    else:
                        default[key] = value

            merge_config(config, user_config)
            logger.debug(f"Loaded config: {config}")
        except (tomllib.TOMLDecodeError, OSError) as e:
            logger.warning(f"Failed to load config file {config_file}: {e}")
            logger.info("Using default configuration")
    else:
        logger.info(f"No config file found at {config_file}, using defaults")

    return config


def save_config(config):
    """Save configuration to XDG config directory."""
    config_dir = get_config_dir()
    config_file = config_dir / "config.toml"

    try:
        config_dir.mkdir(parents=True, exist_ok=True)

        with open(config_file, "wb") as f:
            tomli_w.dump(config, f)
        logger.info(f"Config saved to {config_file}")
        return True
    except OSError as e:
        logger.error(f"Failed to save config to {config_file}: {e}")
        return False


def run_with_timeout(func, timeout_sec, *args, **kwargs):
    """Run a function with a timeout."""
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(func, *args, **kwargs)
        try:
            return future.result(timeout=timeout_sec)
        except FutureTimeoutError:
            logger.error(f"Operation {func.__name__} timed out after {timeout_sec}s")
            # Try to cancel the future
            future.cancel()
            raise TimeoutError(
                f"Operation {func.__name__} timed out after {timeout_sec}s"
            )


class AudioRecorder:
    def __init__(self, device_id=None, device_name=None, config=None):
        logger.info(
            f"Initializing AudioRecorder with device_id={device_id}, device_name={device_name}"
        )
        self.recording = False
        self.audio_data = []
        self.stream = None
        self.audio = None
        self.specified_device_id = device_id
        self.specified_device_name = device_name
        self.notification_id = None
        self.config = config or {}

    def get_16khz_input_device(self):
        """Find an audio input device that supports 16kHz recording."""
        logger.debug("Starting audio device search")
        # Use the existing audio instance if available
        audio = self.audio if self.audio else pyaudio.PyAudio()
        try:
            # If a specific device ID was requested, try it first
            if self.specified_device_id is not None:
                try:
                    device_info = audio.get_device_info_by_index(
                        self.specified_device_id
                    )
                    max_input_channels = device_info.get("maxInputChannels", 0)
                    if isinstance(max_input_channels, int) and max_input_channels > 0:
                        if audio.is_format_supported(
                            rate=16000,
                            input_device=self.specified_device_id,
                            input_channels=1,
                            input_format=pyaudio.paInt16,
                        ):
                            logger.info(
                                f"Using specified device {self.specified_device_id}: {device_info['name']}"
                            )
                            return self.specified_device_id, device_info["name"]
                except (ValueError, OSError):
                    pass

            # If a device name pattern was specified, search for it
            if self.specified_device_name is not None:
                name_pattern = self.specified_device_name.lower()
                for i in range(audio.get_device_count()):
                    try:
                        device_info = audio.get_device_info_by_index(i)
                        device_name = device_info.get("name", "")
                        max_input_channels = device_info.get("maxInputChannels", 0)
                        if (
                            isinstance(max_input_channels, int)
                            and max_input_channels > 0
                            and isinstance(device_name, str)
                            and name_pattern in device_name.lower()
                        ):
                            if audio.is_format_supported(
                                rate=16000,
                                input_device=i,
                                input_channels=1,
                                input_format=pyaudio.paInt16,
                            ):
                                logger.info(
                                    f"Using device matching '{self.specified_device_name}': {i}: {device_name}"
                                )
                                return i, device_name
                    except (ValueError, OSError):
                        continue
                logger.warning(
                    f"No device found matching name pattern '{self.specified_device_name}'"
                )

            # Try the default device at 16kHz
            try:
                default_device_info = audio.get_default_input_device_info()
                default_device = default_device_info["index"]

                if isinstance(default_device, int) and audio.is_format_supported(
                    rate=16000,
                    input_device=default_device,
                    input_channels=1,
                    input_format=pyaudio.paInt16,
                ):
                    logger.info(
                        f"Using default device {default_device}: {default_device_info['name']}"
                    )
                    return default_device, default_device_info["name"]
            except (ValueError, OSError):
                pass

            # Try all devices at 16kHz
            for i in range(audio.get_device_count()):
                device_info = audio.get_device_info_by_index(i)
                max_input_channels = device_info.get("maxInputChannels", 0)
                if isinstance(max_input_channels, int) and max_input_channels > 0:
                    try:
                        if audio.is_format_supported(
                            rate=16000,
                            input_device=i,
                            input_channels=1,
                            input_format=pyaudio.paInt16,
                        ):
                            logger.info(
                                f"Using fallback device {i}: {device_info['name']}"
                            )
                            return i, device_info["name"]
                    except (ValueError, OSError):
                        continue

        finally:
            # Only terminate if we created a new instance
            if audio != self.audio:
                audio.terminate()
        raise RuntimeError("No audio input device supports 16kHz recording")

    def start_recording(self, notify=False):
        """Start recording audio from the best available input device."""
        if LOCK_FILE_PATH.exists():
            try:
                pid = int(LOCK_FILE_PATH.read_text().strip())
                # Check if process exists by sending signal 0 (no-op)
                os.kill(pid, 0)
                print("Recording already in progress", file=sys.stderr)
                return False
            except (ProcessLookupError, ValueError, OSError):
                LOCK_FILE_PATH.unlink()
                print("Removed stale lock file", file=sys.stderr)

        LOCK_FILE_PATH.write_text(str(os.getpid()))

        try:
            # Initialize PyAudio with timeout
            self.audio = run_with_timeout(pyaudio.PyAudio, 5.0)
        except TimeoutError:
            print("Failed to initialize audio system (timeout)", file=sys.stderr)
            LOCK_FILE_PATH.unlink()
            return False

        try:
            # Get audio device with timeout
            device_index, _ = run_with_timeout(self.get_16khz_input_device, 5.0)
        except TimeoutError:
            print("Failed to find compatible audio device (timeout)", file=sys.stderr)
            self.audio.terminate()
            LOCK_FILE_PATH.unlink()
            return False

        chunk = self.config.get("audio", {}).get("chunk_size", 4096)
        format = pyaudio.paInt16
        channels = 1
        sample_rate = 16000  # Required by whisper.cpp

        try:
            # Open audio stream with timeout
            def open_stream():
                if self.audio is None:
                    raise RuntimeError("Audio device not initialized")
                return self.audio.open(
                    format=format,
                    channels=channels,
                    rate=sample_rate,
                    input=True,
                    input_device_index=int(device_index),
                    frames_per_buffer=chunk,
                )

            self.stream = run_with_timeout(open_stream, 5.0)
        except TimeoutError:
            print("Failed to open audio stream (timeout)", file=sys.stderr)
            self.audio.terminate()
            LOCK_FILE_PATH.unlink()
            return False

        self.sample_rate = sample_rate

        self.recording = True
        self.audio_data = []

        print(
            "Recording started... Press Ctrl+C or use '--end' to stop recording",
            file=sys.stderr,
        )

        if notify:
            self.notification_id = send_notification(
                "Recording Started", "Audio recording in progress..."
            )

        def record_audio():
            consecutive_errors = 0
            while self.recording:
                try:
                    if self.stream is not None:
                        # Add a timeout for stream reading
                        data = self.stream.read(chunk, exception_on_overflow=False)
                        self.audio_data.append(data)
                        consecutive_errors = 0  # Reset error counter on success
                except Exception as e:
                    consecutive_errors += 1
                    logger.error(
                        f"Error during recording (attempt {consecutive_errors}): {e}"
                    )
                    if consecutive_errors >= 3:
                        print(
                            f"Too many recording errors, stopping: {e}", file=sys.stderr
                        )
                        self.recording = False
                        break
                    time.sleep(0.1)  # Brief pause before retry

        record_thread = threading.Thread(target=record_audio)
        record_thread.daemon = True
        record_thread.start()

        try:
            while self.recording:
                time.sleep(0.1)
        except KeyboardInterrupt:
            self.recording = False

        logger.debug("Waiting for recording thread to finish")
        record_thread.join(timeout=1)
        if record_thread.is_alive():
            logger.warning("Recording thread did not finish within timeout")

        logger.info("Recording process completed")
        return True

    def save_audio(self, filename):
        """Save recorded audio data to a WAV file with volume normalization."""
        if not self.audio_data:
            return None

        audio_bytes = b"".join(self.audio_data)

        import array

        audio_array = array.array("h")  # signed 16-bit integers
        audio_array.frombytes(audio_bytes)

        max_amplitude = max(abs(x) for x in audio_array)

        if max_amplitude > 0:
            # Normalize to use more of the dynamic range (but not clip)
            target_amplitude = 16384  # About 50% of max 16-bit range
            gain = min(target_amplitude / max_amplitude, 8.0)  # Cap gain at 8x

            for i in range(len(audio_array)):
                audio_array[i] = int(audio_array[i] * gain)
                audio_array[i] = max(
                    -32768, min(32767, audio_array[i])
                )  # Clamp to 16-bit range

        with wave.open(filename, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(audio_array.tobytes())

        return filename

    def cleanup(self):
        """Clean up audio resources."""
        logger.info("Starting cleanup")
        self.recording = False
        if self.stream:
            logger.debug("Stopping and closing audio stream")
            try:
                self.stream.stop_stream()
                self.stream.close()
            except Exception as e:
                logger.error(f"Error closing stream: {e}")
        if self.audio:
            logger.debug("Terminating PyAudio")
            try:
                self.audio.terminate()
            except Exception as e:
                logger.error(f"Error terminating PyAudio: {e}")
        if LOCK_FILE_PATH.exists():
            logger.debug("Removing lock file")
            try:
                LOCK_FILE_PATH.unlink()
            except Exception as e:
                logger.error(f"Error removing lock file: {e}")
        logger.info("Cleanup completed")


def signal_handler(signum, _frame):
    """Handle signals to stop or cancel recording."""
    logger.info(f"Signal {signum} received")
    global recorder, notify_enabled
    if signum == signal.SIGUSR1:
        # Stop recording normally
        logger.info("Stopping recording normally (SIGUSR1)")
        if recorder:
            recorder.recording = False
    elif signum == signal.SIGTERM:
        # Cancel recording - exit immediately
        logger.info("Canceling recording (SIGTERM)")
        if recorder:
            recorder.recording = False
            if notify_enabled:
                send_notification(
                    "Recording Canceled",
                    "Audio recording was canceled",
                    recorder.notification_id,
                )
            recorder.cleanup()
        sys.exit(0)


def execute_with_text(text, command):
    """Execute a command with text as stdin."""
    logger.info(f"Executing command: {command}")
    try:
        result = subprocess.run(
            command,
            input=text,
            text=True,
            shell=True,
        )

        logger.debug(f"Command completed with return code: {result.returncode}")
        return result.returncode == 0

    except Exception as e:
        logger.error(f"Error executing command: {e}")
        print(f"Error executing command: {e}", file=sys.stderr)
        return False


def send_notification(title, message, replace_id=None):
    """Send a desktop notification with optional replacement."""
    try:
        cmd = ["notify-send"]
        if replace_id:
            cmd.extend(["-r", str(replace_id)])
        else:
            cmd.append("-p")  # Print notification ID for future replacement
        cmd.extend([title, message])

        result = subprocess.run(cmd, timeout=5, capture_output=True, text=True)

        # Return the notification ID for future replacement
        if result.stdout.strip().isdigit():
            return int(result.stdout.strip())
        return replace_id
    except Exception:
        # Silently fail if notify-send is not available
        return None


def process_transcription(
    audio_file, config, exec_command=None, notify=False, notification_id=None
):
    """Transcribe audio and optionally execute command with the text."""
    text = transcribe_audio(audio_file, config)

    if text == "[BLANK_AUDIO]":
        send_notification("Transcription Empty", "No speech detected", notification_id)
        return False

    if text:
        if notify:
            send_notification("Transcription Complete", text, notification_id)
        if exec_command:
            execute_with_text(text, exec_command)
        else:
            print(text)
        return True
    return False


def transcribe_audio(audio_file, config):
    """Transcribe audio file using whisper.cpp command line."""
    whisper_config = config.get("whisper", {})
    model_name = whisper_config.get("model", "base.en")

    logger.info(f"Starting transcription of {audio_file} with model {model_name}")
    try:
        # Check if model_name is already a full path
        if model_name.startswith("/") and Path(model_name).exists():
            model_file = model_name
        else:
            model_files = {
                "base.en": "/usr/share/whisper.cpp-model-base.en/ggml-base.en.bin",
                "medium": "/usr/share/whisper.cpp-model-medium/ggml-medium.bin",
                "large-v3-turbo": "/usr/share/whisper.cpp-model-large-v3-turbo/ggml-large-v3-turbo.bin",
            }

            model_file = model_files.get(model_name)

            if not model_file or not Path(model_file).exists():
                for name, file_path in model_files.items():
                    if Path(file_path).exists():
                        model_file = file_path
                        break

        if not model_file or not Path(model_file).exists():
            if model_name.startswith("/"):
                error_msg = f"Whisper model file not found: {model_name}"
            else:
                available_models = [
                    name for name, path in model_files.items() if Path(path).exists()
                ]
                if available_models:
                    error_msg = f"Whisper model '{model_name}' not found. Available models: {', '.join(available_models)}"
                else:
                    error_msg = "No whisper.cpp models found on system. Please install whisper.cpp models."

            logger.error(error_msg)
            print(f"Error: {error_msg}", file=sys.stderr)
            sys.exit(1)

        output_file = audio_file.replace(".wav", "")
        cmd = [
            "whisper-cli",
            "-m",
            model_file,
            "--output-txt",
            "--no-timestamps",
            "-of",
            output_file,
            "--beam-size",
            str(whisper_config.get("beam_size", 5)),
            "--best-of",
            str(whisper_config.get("best_of", 5)),
            "--temperature",
            str(whisper_config.get("temperature", 0.0)),
            "--temperature-inc",
            str(whisper_config.get("temperature_inc", 0.2)),
            "--max-context",
            str(whisper_config.get("max_context", 64)),
            "--entropy-thold",
            str(whisper_config.get("entropy_thold", 2.4)),
            "--prompt",
            whisper_config.get(
                "prompt",
                "software development programming technical coding computer science API database JSON Python JavaScript TypeScript React Node.js Docker Kubernetes Git GitHub",
            ),
            audio_file,
        ]

        logger.debug(f"Running whisper command: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        logger.debug(f"Whisper process completed with return code: {result.returncode}")

        if result.returncode != 0:
            logger.error(f"Whisper failed with return code {result.returncode}")
            logger.error(f"Stderr: {result.stderr}")
            return None

        # Check for output file
        txt_file = output_file + ".txt"
        logger.debug(f"Looking for output file: {txt_file}")
        if Path(txt_file).exists():
            logger.debug("Reading transcription output")
            with open(txt_file, "r") as f:
                text = f.read().strip()
            # Clean up the txt file
            Path(txt_file).unlink()
            logger.info(
                f"Transcription completed, text length: {len(text) if text else 0}"
            )
            return text if text else None
        else:
            # Also check current directory
            current_dir_txt = Path(audio_file).name.replace(".wav", ".txt")
            if Path(current_dir_txt).exists():
                with open(current_dir_txt, "r") as f:
                    text = f.read().strip()
                Path(current_dir_txt).unlink()
                return text if text else None

        return None

    except Exception as e:
        logger.error(f"Exception during transcription: {e}")
        return None


def main():
    logger.info(f"Starting whispertool main function with args: {sys.argv}")
    global recorder, notify_enabled

    # Load configuration
    config = load_config()

    parser = argparse.ArgumentParser(
        description="Audio recording and transcription tool"
    )
    parser.add_argument("--end", action="store_true", help="Stop recording")
    parser.add_argument(
        "--cancel", action="store_true", help="Cancel recording without processing"
    )
    parser.add_argument(
        "--toggle",
        action="store_true",
        help="Toggle recording (stop if running, start if not)",
    )
    parser.add_argument(
        "--exec", type=str, help="Command to execute with transcribed text as stdin"
    )
    parser.add_argument(
        "--notify",
        action="store_true",
        help="Show desktop notifications for recording status and transcription result",
    )
    parser.add_argument("--model", help="Whisper model to use (overrides config file)")
    parser.add_argument(
        "--device",
        type=int,
        help="Audio input device ID to use (overrides config file)",
    )
    parser.add_argument(
        "--device-name",
        type=str,
        help="Audio input device name pattern to match (case-insensitive, overrides --device)",
    )
    parser.add_argument(
        "--init-config",
        action="store_true",
        help="Create default configuration file and exit",
    )
    parser.add_argument(
        "--print-device",
        action="store_true",
        help="Print the audio device that would be used and exit",
    )

    args = parser.parse_args()

    # Handle config initialization
    if args.init_config:
        config_dir = get_config_dir()
        config_file = config_dir / "config.toml"
        if config_file.exists():
            print(f"Config file already exists at {config_file}")
        else:
            if save_config(get_default_config()):
                print(f"Created default config file at {config_file}")
            else:
                print(f"Failed to create config file at {config_file}")
        sys.exit(0)

    # Handle print-device
    if args.print_device:
        # Apply device override from command line if provided
        device_id = (
            args.device if args.device is not None else config["audio"].get("device_id")
        )
        device_name = (
            args.device_name
            if args.device_name is not None
            else config["audio"].get("device_name")
        )
        try:
            recorder = AudioRecorder(
                device_id=device_id, device_name=device_name, config=config
            )
            recorder.audio = pyaudio.PyAudio()
            try:
                dev_index, dev_name = recorder.get_16khz_input_device()
                print(f"{dev_index}: {dev_name}")
            finally:
                recorder.audio.terminate()
        except RuntimeError as e:
            print(f"Error: {e}", file=sys.stderr)
            sys.exit(1)
        sys.exit(0)

    # Apply command line overrides to config
    if args.model:
        config["whisper"]["model"] = args.model
    if args.device is not None:
        config["audio"]["device_id"] = args.device
    if args.device_name is not None:
        config["audio"]["device_name"] = args.device_name
    if args.notify:
        config["notifications"]["enabled"] = True

    # Use config values for device and notifications
    device_id = config["audio"].get("device_id")
    device_name = config["audio"].get("device_name")
    notify_enabled = config["notifications"].get("enabled", False) or args.notify

    recorder = None

    # Set up signal handlers for stopping and canceling recording
    signal.signal(signal.SIGUSR1, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    try:
        if args.toggle:
            # Toggle mode: stop if running, start if not
            if is_recording_in_progress():
                # Process exists, stop it (no command execution in toggle mode when stopping)
                stop_recording_process()
            else:
                # No recording in progress, start recording
                recorder = AudioRecorder(
                    device_id=device_id, device_name=device_name, config=config
                )
                if not recorder.start_recording(notify=notify_enabled):
                    sys.exit(1)

                # Save recorded audio to temporary file
                with tempfile.NamedTemporaryFile(
                    suffix=".wav", delete=False
                ) as tmp_file:
                    audio_file = recorder.save_audio(tmp_file.name)

                if audio_file:
                    # Transcribe the audio and execute command if specified
                    process_transcription(
                        audio_file,
                        config,
                        getattr(args, "exec", None),
                        notify=notify_enabled,
                        notification_id=recorder.notification_id,
                    )

                    # Clean up temporary file
                    os.unlink(audio_file)
        elif args.end:
            # Stop recording mode
            stop_recording_process()
        elif args.cancel:
            # Cancel recording mode
            cancel_recording_process()
        else:
            # Start recording mode
            recorder = AudioRecorder(
                device_id=device_id, device_name=device_name, config=config
            )
            if not recorder.start_recording(notify=notify_enabled):
                sys.exit(1)

            # Save recorded audio to temporary file
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp_file:
                audio_file = recorder.save_audio(tmp_file.name)

            if audio_file:
                # Transcribe the audio and execute command if specified
                process_transcription(
                    audio_file,
                    config,
                    getattr(args, "exec", None),
                    notify=notify_enabled,
                    notification_id=recorder.notification_id,
                )

                # Clean up temporary file
                os.unlink(audio_file)

    except KeyboardInterrupt:
        pass
    except Exception:
        sys.exit(1)
    finally:
        if recorder:
            recorder.cleanup()


if __name__ == "__main__":
    main()
