# pipeline/master.py
from pedalboard import Pedalboard, Compressor, Gain, HighShelfFilter
from pedalboard.io import AudioFile
import os

def auto_master(path_in, path_out, analysis):
    """
    Simple automatic mastering chain using pedalboard.
    Writes output to `path_out` (absolute path under MEDIA_ROOT).
    """
    board = Pedalboard()
    try:
        rms = float(analysis.get("rms", 0.0))
        crest = float(analysis.get("crest_factor", 0.0))
        centroid = float(analysis.get("centroid", 0.0))
    except Exception:
        rms = 0.0; crest = 0.0; centroid = 0.0

    # gain
    if rms < 0.05:
        board.append(Gain(gain_db=6.0))
    elif rms > 0.12:
        board.append(Gain(gain_db=-2.5))

    # compression
    if crest > 10:
        board.append(Compressor(threshold_db=-18, ratio=3.5))
    elif crest < 6:
        board.append(Compressor(threshold_db=-8, ratio=1.5))

    # simple high shelf for brightening or softening
    if centroid < 1500:
        board.append(HighShelfFilter(cutoff_frequency_hz=5000, gain_db=2.0))
    elif centroid > 3000:
        board.append(HighShelfFilter(cutoff_frequency_hz=6000, gain_db=-2.0))

    # process
    with AudioFile(path_in) as f:
        audio = f.read(f.frames)
        sr = f.samplerate

    processed = board(audio, sr)

    # ensure parent exists
    os.makedirs(os.path.dirname(path_out), exist_ok=True)

    # write processed file
    # pedalboard expects writing via AudioFile too
    with AudioFile(path_out, 'w', sr, processed.shape[0]) as f:
        f.write(processed)
