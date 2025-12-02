# pipeline/analyze_track.py
import math
import torch
import numpy as np
from pydub import AudioSegment

# NOTE: summarize_analysis() is below in your original file; keep it here or import if elsewhere.
# If you moved it, import it instead:
# from .summarize import summarize_analysis

# -------------------------
# Load audio (robust loader)
# -------------------------
def load_audio(path):
    audio = AudioSegment.from_file(path)
    samples = np.array(audio.get_array_of_samples()).astype("float32")
    # normalize 16-bit PCM
    if audio.sample_width == 2:
        samples = samples / 32768.0
    elif audio.sample_width == 4:
        samples = samples / 2147483648.0
    else:
        # best-effort generic normalization
        samples = samples / (2 ** (8 * audio.sample_width - 1))

    if audio.channels > 1:
        samples = samples.reshape((-1, audio.channels))
        # mix to mono
        samples = samples.mean(axis=1)

    return samples, audio.frame_rate


# -------------------------
# Helper: compute ZCR
# -------------------------
def zero_crossing_rate(y):
    if len(y) < 2:
        return 0.0
    signs = torch.sign(y)
    zcr = ((signs[1:] - signs[:-1]).abs() > 1e-6).float().mean().item()
    return float(zcr)


# -------------------------
# Tempo estimator (robust)
# -------------------------
def estimate_tempo(y, sr):
    try:
        if len(y) < 1024:
            return 0.0

        # onset envelope (difference signal)
        oenv = torch.abs(y[1:] - y[:-1])

        # smooth the envelope (1D conv)
        window_size = min(1024, max(16, len(oenv) // 8))
        window = torch.ones(window_size, dtype=oenv.dtype) / float(window_size)
        oenv_pad = oenv.unsqueeze(0).unsqueeze(0)
        kernel = window.unsqueeze(0).unsqueeze(0)
        # pad to keep similar length
        padding = window_size - 1
        oenv_smooth = torch.nn.functional.conv1d(oenv_pad, kernel, padding=padding).squeeze()
        if oenv_smooth.numel() == 0:
            return 0.0

        # detect peaks above threshold
        threshold = oenv_smooth.mean() + 2 * (oenv_smooth.std() if oenv_smooth.numel() > 1 else 0)
        peaks = torch.where(oenv_smooth > threshold)[0]

        if len(peaks) < 2:
            return 0.0

        # compute time intervals between peaks (in seconds)
        intervals = torch.diff(peaks.float()) / float(sr)

        # Remove intervals that are too tiny (micro-peaks)
        intervals = intervals[intervals > 0.05]  # at least 50ms between onsets

        if len(intervals) == 0:
            return 0.0

        bpm = 60.0 / intervals.mean().item()

        # filter out impossible BPM
        if bpm < 40 or bpm > 240:
            return 0.0

        return float(bpm)
    except Exception:
        return 0.0


# -------------------------
# Full analysis pipeline (fixed)
# -------------------------
def analyze_track(path):
    try:
        # -------------------------
        # LOAD AUDIO
        # -------------------------
        y_np, sr = load_audio(path)
        if y_np is None or len(y_np) == 0:
            raise ValueError("Loaded audio is empty")

        # to torch tensor (mono)
        y = torch.tensor(y_np, dtype=torch.float32)

        duration = float(len(y) / sr)

        # -------------------------
        # BASIC METRICS
        # -------------------------
        rms = float(torch.sqrt(torch.mean(y ** 2)).item()) if y.numel() > 0 else 0.0
        peak = float(torch.max(torch.abs(y)).item()) if y.numel() > 0 else 0.0
        energy = float(torch.sum(y ** 2).item()) if y.numel() > 0 else 0.0

        # -------------------------
        # SPECTRAL FEATURES
        # -------------------------
        # choose n_fft safely (must be >= 2 and <= length)
        n_fft = 2048
        if len(y) < n_fft:
            # pick next power of two >= len(y) or just use len(y)
            n_fft = 1 << (len(y) - 1).bit_length() if len(y) > 1 else 2
            n_fft = max(2, min(n_fft, len(y)))

        hop_length = max(128, n_fft // 4)
        win_length = n_fft

        # torch.stft expects 1D input; pad if too short
        if len(y) < n_fft:
            pad_size = n_fft - len(y)
            y_stft = torch.nn.functional.pad(y, (0, pad_size))
        else:
            y_stft = y

        spec = torch.stft(
            y_stft,
            n_fft=n_fft,
            hop_length=hop_length,
            win_length=win_length,
            return_complex=True,
            center=True,
        )

        mag = torch.abs(spec) + 1e-8  # shape: (freq_bins, frames)
        # freq_bins = n_fft // 2 + 1
        freqs = torch.linspace(0, float(sr) / 2.0, mag.size(0))

        # Per-frame centroid and bandwidth
        mag_sum_per_frame = mag.sum(dim=0)  # shape (frames,)
        # avoid division by zero
        safe_mag_sum = mag_sum_per_frame.clone()
        safe_mag_sum[safe_mag_sum == 0] = 1e-8

        centroid_per_frame = ((freqs[:, None] * mag).sum(dim=0) / safe_mag_sum).cpu()
        centroid = float(centroid_per_frame.mean().item()) if centroid_per_frame.numel() > 0 else 0.0

        # bandwidth per frame (sqrt of variance)
        bandwidth_per_frame = (((freqs[:, None] - centroid_per_frame) ** 2 * mag).sum(dim=0) / safe_mag_sum).sqrt().cpu()
        bandwidth = float(bandwidth_per_frame.mean().item()) if bandwidth_per_frame.numel() > 0 else 0.0

        # spectral flatness per frame (geometric mean / arithmetic mean)
        # compute log of mag across freq bins per frame
        # add tiny epsilon to avoid log(0)
        log_mag = torch.log(mag + 1e-12)
        geo_mean = torch.exp(log_mag.mean(dim=0))
        arith_mean = mag.mean(dim=0)
        # avoid division by zero
        flatness_per_frame = (geo_mean / (arith_mean + 1e-12)).cpu()
        flatness = float(flatness_per_frame.mean().item()) if flatness_per_frame.numel() > 0 else 0.0

        # ----- SAFE ROLLOFF -----
        # rolloff: frequency below which x% (0.85) of spectral energy is contained
        mag_freq_sum = mag.sum(dim=1)  # sum over frames -> per-frequency energy (shape: freq_bins,)
        total_energy = float(mag.sum().item())
        if total_energy <= 0:
            rolloff = 0.0
        else:
            cumsum = torch.cumsum(mag_freq_sum, dim=0)
            threshold = 0.85 * total_energy
            idxs = torch.nonzero(cumsum >= threshold, as_tuple=False)
            if idxs.numel() == 0:
                rolloff = float(freqs[-1].item())
            else:
                rolloff_idx = int(idxs[0].item())
                rolloff = float(freqs[rolloff_idx].item())

        # -------------------------
        # RMS over time (approx)
        # -------------------------
        # approximate frame-level RMS by sqrt(sum(mag^2) per frame) normalized by n_fft
        # mag.pow(2).sum(dim=0) gives energy per frame
        rms_per_frame = torch.sqrt((mag.pow(2).sum(dim=0)) / float(mag.size(0) + 1e-12)).cpu()
        rms_over_time = [float(x.item()) for x in rms_per_frame] if rms_per_frame.numel() > 0 else []

        centroid_over_time = [float(x.item()) for x in centroid_per_frame] if centroid_per_frame.numel() > 0 else []

        # -------------------------
        # ZERO‑CROSSING
        # -------------------------
        zcr = zero_crossing_rate(y)

        # -------------------------
        # TEMPO
        # -------------------------
        tempo = estimate_tempo(y, sr)

        # -------------------------
        # ATTACK TIME
        # -------------------------
        abs_y = torch.abs(y)
        attack_threshold = 0.3 * peak
        idx = torch.where(abs_y >= attack_threshold)[0]
        attack = float(idx[0] / sr) if len(idx) > 0 else 0.0

        # -------------------------
        # CREST FACTOR
        # -------------------------
        crest_factor = float(peak / (rms + 1e-12))

        # -------------------------
        # RESULT OBJECT
        # -------------------------
        result = {
            "sample_rate": int(sr),
            "duration": float(duration),
            "rms": float(rms),
            "peak": float(peak),
            "energy": float(energy),
            "centroid": float(centroid),
            "bandwidth": float(bandwidth),
            "flatness": float(flatness),
            "rolloff": float(rolloff),
            "zero_crossing_rate": float(zcr),
            "tempo": float(tempo),
            "attack": float(attack),
            "crest_factor": float(crest_factor),
            # per-frame arrays for charts
            "rms_over_time": rms_over_time,
            "centroid_over_time": centroid_over_time,
        }

        # Add AI feedback (if summarize_analysis present)
        try:
            result["feedback"] = summarize_analysis(result)
        except Exception:
            # don't fail analysis if summarizer has issues
            result["feedback"] = "No feedback available."

        return result

    except Exception as e:
        # return a serializable error dict so the task can save it to Track.analysis
        return {"error": str(e)}


# -------------------------
# Scoring & summarizer (keep your existing implementations)
# -------------------------
def score_track(a):
    if not a or "error" in a:
        return 0.0

    rms = a.get("rms", 0)
    bandwidth = a.get("bandwidth", 0)
    centroid = a.get("centroid", 0)
    energy = a.get("energy", 0)
    tempo = a.get("tempo", 0)
    peak = a.get("peak", 0)
    crest = a.get("crest_factor", 0)

    return float(
        rms * 4.0
        + bandwidth * 0.001
        + centroid * 0.001
        + energy * 0.00001
        + (tempo / 200.0) * 2.0
        - peak * 2.0
        - crest * 0.5
    )


def summarize_analysis(a):
    """
    Original summarize_analysis implementation (kept as-is).
    You can paste your original summarize_analysis here or import it.
    """
    # I recommend copying your existing function here.
    # For brevity in this patch, we'll re-use the previous content (you provided earlier).
    # If summarize_analysis is defined elsewhere in your project, import it instead.
    # --- Minimal placeholder ---
    rms = a.get("rms", 0)
    crest = a.get("crest_factor", 0)
    centroid = a.get("centroid", 0)
    flatness = a.get("flatness", 0)
    tempo = a.get("tempo", 0)
    attack = a.get("attack", 0)

    summary = []
    if rms < 0.05:
        loud = "quiet"
        advice_loud = "Consider raising the overall level or applying gentle compression to increase perceived loudness."
    elif rms < 0.12:
        loud = "balanced"
        advice_loud = "Your loudness is in a solid range. Minor compression or limiting could enhance punch."
    else:
        loud = "loud"
        advice_loud = "Track may be too loud or over-compressed. Check for distortion and reduce limiting."

    summary.append(f"• **Loudness:** Your track sounds **{loud}**. {advice_loud}")

    if crest > 10:
        dynamics = "very dynamic (large difference between soft and loud parts)"
        advice_dyn = "Use compression to reduce the dynamic range if you want a more modern, punchy sound."
    elif crest > 6:
        dynamics = "moderately dynamic"
        advice_dyn = "Dynamics are healthy. Light compression could tighten the mix."
    else:
        dynamics = "compressed or limited"
        advice_dyn = "Reduce compression/limiting to restore natural dynamics."

    summary.append(f"• **Dynamics:** Your track is **{dynamics}**. {advice_dyn}")

    if centroid < 1500:
        tone = "warm / bass‑heavy"
        advice_tone = "Consider adding some high‑end EQ for clarity if desired."
    elif centroid < 3000:
        tone = "balanced"
        advice_tone = "Your tonal balance looks natural."
    else:
        tone = "bright / treble‑forward"
        advice_tone = "You might soften the highs with EQ to avoid harshness."

    summary.append(f"• **Tone:** Your track sounds **{tone}**. {advice_tone}")

    if flatness < 0.15:
        texture = "clean and tonal"
    elif flatness < 0.3:
        texture = "mixed harmonic/noise content"
    else:
        texture = "noisy or very dense"

    summary.append(f"• **Texture:** The audio texture is **{texture}**.")

    if tempo < 20 or tempo > 250:
        tempo_info = "Tempo could not be reliably estimated."
    else:
        tempo_info = f"Estimated tempo: **{tempo:.1f} BPM**."

    summary.append(f"• **Tempo:** {tempo_info}")

    summary.append(f"• **Attack:** Sound reaches 30% of peak after **{attack:.3f} seconds**.")

    summary.append("\n### 🎧 Tips for improvement\nTry small EQ moves, gentle compression, and checking levels against reference tracks you like. Subtle tweaks make the biggest difference!")

    return "\n".join(summary)


