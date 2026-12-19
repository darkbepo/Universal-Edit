// "Make it fit under N MB" helpers (port of the desktop app's sizing.py).
import { ConversionError } from "../core/types";

const MB = 1024 * 1024;
export const TWO_PASS_ENCODERS = new Set(["libx264", "libvpx"]);
const OVERHEAD = 0.97; // leave ~3 % for the container

export function videoKbpsFor(targetMb: number, seconds: number, audioKbps: number): number {
  if (seconds <= 0) throw new ConversionError("Couldn't read the video's length, so the target size can't be used.");
  const kbps = Math.floor(((targetMb * MB * 8) / 1000 / seconds) * OVERHEAD - audioKbps);
  if (kbps < 50) {
    const need = ((50 + audioKbps) * 1000 * seconds) / 8 / MB / OVERHEAD;
    throw new ConversionError(`${targetMb} MB is too small for ${seconds.toFixed(0)} seconds of video — it needs at least about ${need.toFixed(1)} MB. Trim it, remove the audio, or choose a bigger size.`);
  }
  return kbps;
}

export function audioKbpsFor(targetMb: number, seconds: number): number {
  if (seconds <= 0) throw new ConversionError("Couldn't read the audio's length, so the target size can't be used.");
  const kbps = Math.floor(((targetMb * MB * 8) / 1000 / seconds) * OVERHEAD);
  if (kbps < 24) throw new ConversionError(`${targetMb} MB is too small for ${seconds.toFixed(0)} seconds of audio. Trim it or choose a bigger size.`);
  return Math.min(kbps, 320);
}

const LOSSLESS_AUDIO = ["flac", "alac", "wavpack", "truehd", "mlp", "tta", "ape"];

/** kbps of the first audio stream in FFmpeg's `-i` report (port of ffmpeg.py `_audio_kbps`): as
 * stated, else a guess from its codec (lossless ≈ 60 % of PCM, anything else 192 kbps — on the
 * high side, so a size isn't missed). 0 = no audio. */
export function audioKbpsOf(log: string): number {
  const line = /Stream #\d+:\d+.*?: Audio: .*/.exec(log)?.[0];
  if (!line) return 0;
  const stated = /(\d+) kb\/s/.exec(line);
  if (stated) return Math.max(1, Number(stated[1]));
  const codec = /Audio: (\w+)/.exec(line)?.[1] ?? "";
  const rate = Number(/(\d+) Hz/.exec(line)?.[1] ?? 0);
  const layout = /Hz, ([^,]+)/.exec(line)?.[1]?.trim() ?? "";
  const surround = /^(\d+)\.(\d)/.exec(layout); // "5.1(side)" → 6
  const channels = layout === "mono" ? 1 : surround ? Number(surround[1]) + Number(surround[2]) : 2;
  const pcm = (rate * channels * 16) / 1000;
  if (codec.startsWith("pcm_")) return Math.round(pcm) || 1536;
  if (LOSSLESS_AUDIO.includes(codec)) return Math.round(pcm * 0.6) || 900;
  return 192;
}
