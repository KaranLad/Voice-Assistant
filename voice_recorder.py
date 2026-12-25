"""
Voice recording module for a beginner voice assistant.

- Records from default input device (laptop mic or Bluetooth mic set as system default)
- Format: 16 kHz, mono, 16-bit PCM WAV
- Start: when you run the script
- Stop: press Enter
- After save: optionally play the recording from the same script
"""

from __future__ import annotations

import queue
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf

# Audio settings (as required)
SAMPLE_RATE = 16000  # 16 kHz
CHANNELS = 1  # Mono
DTYPE = "int16"  # 16-bit PCM
SUBTYPE = "PCM_16"  # WAV subtype
# Short post-Enter buffer to avoid cutting off the final syllables before the stream stops.
POST_RECORD_BUFFER_SECONDS = 0.40

# Output folder
RECORDINGS_DIR = Path(__file__).resolve().parent / "recordings"


def list_input_devices() -> None:
    """Print available input devices so user can confirm which mic is active."""
    print("\nAvailable input devices:")
    devices = sd.query_devices()
    default_input = sd.default.device[0]
    for idx, dev in enumerate(devices):
        if dev["max_input_channels"] > 0:
            marker = " (default)" if idx == default_input else ""
            print(
                f"  [{idx}] {dev['name']} - {dev['max_input_channels']} ch, "
                f"default sr {int(dev['default_samplerate'])} Hz{marker}"
            )
    print()


def make_output_path() -> Path:
    """Create recordings folder and return a timestamped WAV path."""
    RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return RECORDINGS_DIR / f"recording_{timestamp}.wav"


def play_audio(path: Path) -> None:
    """Play a saved recording through an explicit output device (index 4: Headphones - Nirvana Ion ANC)."""
    if not path.exists():
        print(f"File not found: {path}")
        return

    data, sample_rate = sf.read(str(path), dtype="float32")
    duration = len(data) / float(sample_rate) if sample_rate else 0.0
    output_device_index = 4  # Headphones - Nirvana Ion ANC (explicit output device)
    print(f"\nPlaying: {path.name}")
    print(f"Duration: {duration:.2f}s | {sample_rate} Hz")
    print(f"(Playing on output device [{output_device_index}] Headphones - Nirvana Ion ANC...)")
    sd.play(data, sample_rate, device=output_device_index)
    sd.wait()  # Wait until playback finishes
    print("Playback finished.")


def get_latest_recording() -> Path | None:
    """Return the most recent WAV recording, if any."""
    if not RECORDINGS_DIR.exists():
        return None
    files = sorted(RECORDINGS_DIR.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None


def boost_low_audio(
    path: Path,
    max_gain: float = 12.0,
    target_peak: float = 0.85,
) -> float:
    """
    Gently amplify a quiet recording and save it back as PCM_16 WAV.

    This helps low-voice / quiet-mic recordings: speech becomes loud enough for
    speech-to-text and playback. Pure silence is left untouched.
    Returns the gain that was applied (1.0 = no change).
    """
    try:
        data, sr = sf.read(str(path), dtype="float32")
    except Exception:
        return 1.0
    if len(data) == 0:
        return 1.0
    if data.ndim > 1:
        data = np.mean(data, axis=1).astype("float32")

    peak = float(np.max(np.abs(data)))
    # Do not amplify silence/noise floor; do not re-amplify already loud audio.
    if peak < 0.0012 or peak >= 0.5:
        return 1.0

    gain = min(target_peak / peak, max_gain)
    if gain <= 1.05:
        return 1.0

    boosted = np.clip(data * gain, -0.98, 0.98)
    sf.write(str(path), boosted, sr, subtype=SUBTYPE)
    return round(float(gain), 2)


def record_until_enter(device: int | None = None) -> Path:
    """
    Record audio until the user presses Enter.

    Args:
        device: Optional sounddevice input device index. None = system default
                (use this for your laptop mic or Bluetooth mic when it's set
                as the default recording device in OS settings).

    Returns:
        Path to the saved WAV file.
    """
    output_path = make_output_path()
    audio_queue: queue.Queue[np.ndarray] = queue.Queue()
    stop_event = threading.Event()

    def callback(indata: np.ndarray, frames: int, time_info, status) -> None:
        """Called by sounddevice for each audio block."""
        if status:
            # Print warnings (e.g., buffer over/underflow) without stopping.
            print(f"[audio status] {status}", file=sys.stderr)
        # Copy because indata buffer is reused by the stream.
        audio_queue.put(indata.copy())

    def writer() -> None:
        """Write queued audio blocks to the WAV file."""
        with sf.SoundFile(
            output_path,
            mode="w",
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            subtype=SUBTYPE,
        ) as audio_file:
            while not stop_event.is_set() or not audio_queue.empty():
                try:
                    data = audio_queue.get(timeout=0.2)
                except queue.Empty:
                    continue
                audio_file.write(data)

    # Show device info so it's clear which mic is being used.
    list_input_devices()
    if device is None:
        dev_info = sd.query_devices(kind="input")
        print(f"Using default input device: {dev_info['name']}")
    else:
        dev_info = sd.query_devices(device)
        print(f"Using selected input device: [{device}] {dev_info['name']}")

    print(f"Output file: {output_path}")
    print("\nRecording started... Press ENTER to stop.\n")

    writer_thread = threading.Thread(target=writer, daemon=True)
    writer_thread.start()

    try:
        with sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype=DTYPE,
            device=device,
            callback=callback,
        ):
            # Block until user presses Enter.
            input()
            # Keep the input stream alive briefly so the last spoken words
            # (still in driver/callback buffers) are captured before stopping.
            if POST_RECORD_BUFFER_SECONDS > 0:
                print(f"Stopping... capturing final {POST_RECORD_BUFFER_SECONDS:.2f}s of audio.")
                time.sleep(POST_RECORD_BUFFER_SECONDS)
    except KeyboardInterrupt:
        # Also allow Ctrl+C as a fallback stop.
        print("\nStopping (Ctrl+C)...")
    finally:
        # Signal writer to finish, then wait for queued frames to be fully written.
        stop_event.set()
        writer_thread.join()

    duration_seconds = 0.0
    original_peak = 0.0
    original_rms = 0.0
    peak = 0.0
    rms = 0.0
    gain = 1.0
    if output_path.exists():
        info = sf.info(str(output_path))
        duration_seconds = info.duration
        audio, _ = sf.read(str(output_path), dtype="float32")
        if len(audio):
            original_peak = float(np.max(np.abs(audio)))
            original_rms = float(np.sqrt(np.mean(audio ** 2)))
        # Low-voice support: amplify quiet recordings before transcription.
        gain = boost_low_audio(output_path)
        audio, _ = sf.read(str(output_path), dtype="float32")
        if len(audio):
            peak = float(np.max(np.abs(audio)))
            rms = float(np.sqrt(np.mean(audio ** 2)))

    print("Recording stopped.")
    print(f"Saved: {output_path}")
    print(f"Duration: {duration_seconds:.2f} seconds | {SAMPLE_RATE} Hz | Mono | WAV (PCM_16)")
    print(f"Input level: peak={peak:.4f}, rms={rms:.4f}")
    if gain > 1.0:
        print(f"Low voice detected (original peak={original_peak:.4f}, rms={original_rms:.4f}) -> boosted x{gain:.1f}")
    if original_peak < 0.01 or original_rms < 0.001:
        print("NOTE: Voice level was very low. Move closer to the mic / increase Windows mic volume if results are unclear.")

    return output_path


def print_usage() -> None:
    """Show simple usage help."""
    print(
        "Usage:\n"
        "  python voice_recorder.py                 # record (default mic)\n"
        "  python voice_recorder.py 1               # record using input device index 1\n"
        "  python voice_recorder.py --play-last     # play latest saved recording\n"
        "  python voice_recorder.py --play <file>   # play a specific recording file\n"
        "  python voice_recorder.py --list          # list saved recordings\n"
    )


def main() -> None:
    """Entry point: record, or play/list recordings."""
    args = sys.argv[1:]

    # Play latest recording
    if args and args[0] == "--play-last":
        latest = get_latest_recording()
        if not latest:
            print("No recordings found in the recordings folder.")
            sys.exit(1)
        play_audio(latest)
        return

    # Play a specific recording
    if args and args[0] == "--play":
        if len(args) < 2:
            print("Please provide a file path. Example: python voice_recorder.py --play recordings\\recording.wav")
            sys.exit(1)
        play_audio(Path(args[1]))
        return

    # List recordings
    if args and args[0] == "--list":
        RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
        files = sorted(RECORDINGS_DIR.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not files:
            print(f"No recordings found in: {RECORDINGS_DIR}")
            return
        print(f"Recordings in {RECORDINGS_DIR}:")
        for i, f in enumerate(files, start=1):
            try:
                info = sf.info(str(f))
                dur = f"{info.duration:.2f}s"
            except Exception:
                dur = "?"
            print(f"  {i}. {f.name}  ({dur})")
        return

    # Help
    if args and args[0] in {"-h", "--help"}:
        print_usage()
        return

    # Record mode (default)
    device = None
    if len(args) > 0:
        try:
            device = int(args[0])
        except ValueError:
            print(f"Invalid argument: {args[0]!r}")
            print_usage()
            sys.exit(1)

    try:
        saved_path = record_until_enter(device=device)
    except Exception as exc:
        print(f"\nError: {exc}")
        print(
            "\nTroubleshooting:\n"
            "- Make sure a microphone is connected/enabled.\n"
            "- For Bluetooth mic, pair it and set it as the default input device in Windows Sound settings.\n"
            "- Install dependencies: pip install -r requirements.txt"
        )
        sys.exit(1)

    # Option to listen to the recording right after saving (from the same place/script).
    choice = input("\nPlay this recording now? (p = play, Enter = continue): ").strip().lower()
    if choice == "p":
        try:
            play_audio(saved_path)
        except Exception as exc:
            print(f"Could not play audio: {exc}")
            print(f"You can play it manually from: {saved_path}")

    # This is where the next step (speech-to-text) will be called later.
    print("\nNext step: transcribe this audio to text (we'll add this module next).")


if __name__ == "__main__":
    main()