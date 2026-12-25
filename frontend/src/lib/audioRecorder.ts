/**
 * Browser microphone recorder that outputs 16 kHz mono PCM_16 WAV.
 *
 * Why WAV directly? The Python backend uses soundfile + speech_to_text.py,
 * which expects WAV. Encoding WAV in the browser avoids WebM/Opus conversion
 * issues and keeps the exact 16 kHz / mono / PCM_16 format used by the project.
 */

const TARGET_SAMPLE_RATE = 16000;

function mapMicrophoneError(error: unknown): Error {
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError" || name === "PermissionDeniedError") {
    return new Error(
      "Microphone permission denied. Allow microphone access in your browser settings and try again.",
    );
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return new Error("No microphone found. Connect a microphone and try again.");
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return new Error("Microphone is busy or blocked by another application.");
  }
  if (name === "SecurityError") {
    return new Error(
      "Microphone requires a secure context (https:// or http://localhost).",
    );
  }
  return new Error(
    error instanceof Error ? error.message : "Could not access the microphone.",
  );
}

function encodeWav(samples: Float32Array, sampleRate: number): Blob {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);

  const writeString = (offset: number, text: string) => {
    for (let i = 0; i < text.length; i += 1) {
      view.setUint8(offset + i, text.charCodeAt(i));
    }
  };

  writeString(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  writeString(8, "WAVE");
  writeString(12, "fmt ");
  view.setUint32(16, 16, true); // PCM chunk size
  view.setUint16(20, 1, true); // PCM format
  view.setUint16(22, 1, true); // Mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true); // Byte rate (16-bit mono)
  view.setUint16(32, 2, true); // Block align
  view.setUint16(34, 16, true); // Bits per sample
  writeString(36, "data");
  view.setUint32(40, samples.length * 2, true);

  let offset = 44;
  for (let i = 0; i < samples.length; i += 1) {
    const clamped = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(offset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
    offset += 2;
  }

  return new Blob([buffer], { type: "audio/wav" });
}

function resampleLinear(
  input: Float32Array,
  inputRate: number,
  outputRate: number,
): Float32Array {
  if (inputRate === outputRate || input.length === 0) return input;
  const outLength = Math.max(1, Math.round((input.length / inputRate) * outputRate));
  const output = new Float32Array(outLength);
  const ratio = inputRate / outputRate;

  for (let i = 0; i < outLength; i += 1) {
    const position = i * ratio;
    const start = Math.floor(position);
    const fraction = position - start;
    const next = Math.min(start + 1, input.length - 1);
    output[i] = input[start] * (1 - fraction) + input[next] * fraction;
  }
  return output;
}

export class AudioRecorder {
  private stream: MediaStream | null = null;
  private context: AudioContext | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private processor: ScriptProcessorNode | null = null;
  private silentGain: GainNode | null = null;
  private chunks: Float32Array[] = [];
  private totalSamples = 0;

  onLevel?: (level: number) => void;

  get isRecording(): boolean {
    return this.stream !== null;
  }

  async start(): Promise<void> {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error(
        "Microphone recording is not supported in this browser. Use a modern browser on https:// or http://localhost.",
      );
    }

    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
    } catch (error) {
      throw mapMicrophoneError(error);
    }

    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) {
      this.cleanup();
      throw new Error("Web Audio API is not supported in this browser.");
    }

    this.chunks = [];
    this.totalSamples = 0;
    this.context = new AudioCtx();
    this.source = this.context.createMediaStreamSource(this.stream);
    this.processor = this.context.createScriptProcessor(4096, 1, 1);

    this.processor.onaudioprocess = (event) => {
      const input = event.inputBuffer.getChannelData(0);
      const copy = new Float32Array(input);
      this.chunks.push(copy);
      this.totalSamples += copy.length;

      let sum = 0;
      for (let i = 0; i < copy.length; i += 1) sum += copy[i] * copy[i];
      this.onLevel?.(Math.sqrt(sum / copy.length));
    };

    this.source.connect(this.processor);
    // ScriptProcessorNode needs a connection to destination to fire onaudioprocess.
    // Gain is 0 so no sound is played back (avoids echo).
    this.silentGain = this.context.createGain();
    this.silentGain.gain.value = 0;
    this.processor.connect(this.silentGain);
    this.silentGain.connect(this.context.destination);
  }

  stop(): Blob {
    if (!this.stream || !this.context) {
      throw new Error("Recording is not active.");
    }
    const sourceRate = this.context.sampleRate;
    this.cleanup();

    if (this.totalSamples === 0) {
      throw new Error("No audio was captured. Please speak and try again.");
    }

    const merged = new Float32Array(this.totalSamples);
    let offset = 0;
    for (const chunk of this.chunks) {
      merged.set(chunk, offset);
      offset += chunk.length;
    }
    this.chunks = [];

    const resampled = resampleLinear(merged, sourceRate, TARGET_SAMPLE_RATE);
    return encodeWav(resampled, TARGET_SAMPLE_RATE);
  }

  cancel(): void {
    this.chunks = [];
    this.totalSamples = 0;
    this.cleanup();
  }

  private cleanup(): void {
    try {
      this.processor?.disconnect();
      this.source?.disconnect();
      this.silentGain?.disconnect();
      this.stream?.getTracks().forEach((track) => track.stop());
      void this.context?.close();
    } catch {
      // Ignore cleanup errors.
    }
    this.processor = null;
    this.source = null;
    this.silentGain = null;
    this.stream = null;
    this.context = null;
    this.onLevel = undefined;
  }
}
