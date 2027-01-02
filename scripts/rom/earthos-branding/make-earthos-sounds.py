#!/usr/bin/env python3
"""Synthesize the ORIGINAL EarthOS default sounds as WAV files (EarthOS 1.2 deep system layer).

Three short pieces in the EarthOS "spark" spirit — soft bell partials over an A-major pentatonic,
nothing sampled or copied, pure additive synthesis with the Python standard library only (math +
wave; deterministic, no randomness, no numpy). The workflow converts them to Ogg Vorbis with
ffmpeg and make-sounds-manifest.py lands the OGGs in /system/product/media/audio/:

  ringtones/Spark.wav       (~16 s, a looping four-note spark motif with a low pad)
  notifications/Glint.wav   (~1.3 s, a two-note rising chime)
  alarms/Dawnrise.wav       (~12 s, a brighter rising arpeggio that repeats)

The filenames (minus extension) must match make-branding-props.py's ro.config.ringtone /
ro.config.notification_sound / ro.config.alarm_alert values.

  make-earthos-sounds.py --out-dir DIR
"""
import argparse
import math
import os
import wave

RATE = 44100
AMP = 0.28          # master level, headroom for the partials

# A-major pentatonic (A4 = 440 Hz)
A4, B4, CS5, E5, A5, CS6 = 440.0, 493.88, 554.37, 659.26, 880.0, 1108.73
A3, A2 = 220.0, 110.0


def bell(t, freq, dur, level=1.0):
    """A soft bell: three inharmonic-ish partials with an exponential decay."""
    if t < 0 or t >= dur:
        return 0.0
    env = math.exp(-3.2 * t / dur) * min(1.0, t / 0.008)
    s = (math.sin(2 * math.pi * freq * t)
         + 0.42 * math.sin(2 * math.pi * freq * 2.004 * t)
         + 0.18 * math.sin(2 * math.pi * freq * 2.99 * t))
    return level * env * s / 1.6


def pad(t, freq, dur, level=1.0):
    """A slow sine pad with a gentle attack and release."""
    if t < 0 or t >= dur:
        return 0.0
    a = min(1.0, t / 0.6)
    r = min(1.0, (dur - t) / 0.8)
    s = math.sin(2 * math.pi * freq * t) + 0.35 * math.sin(2 * math.pi * freq * 2.0 * t)
    return level * a * r * s / 1.35


def render(length, events, pads=()):
    """events: (start, freq, dur, level) bells; pads: (start, freq, dur, level)."""
    n = int(length * RATE)
    left, right = [0.0] * n, [0.0] * n
    for start, freq, dur, level in events:
        i0, i1 = int(start * RATE), min(n, int((start + dur) * RATE))
        for i in range(i0, i1):
            t = i / RATE - start
            v = bell(t, freq, dur, level)
            # a light stereo shimmer: the right channel is a hair detuned
            left[i] += v
            right[i] += bell(t, freq * 1.0012, dur, level)
    for start, freq, dur, level in pads:
        i0, i1 = int(start * RATE), min(n, int((start + dur) * RATE))
        for i in range(i0, i1):
            t = i / RATE - start
            v = pad(t, freq, dur, level)
            left[i] += v
            right[i] += v
    return left, right


def write_wav(path, left, right):
    frames = bytearray()
    for l, r in zip(left, right):
        for v in (l, r):
            x = max(-1.0, min(1.0, v * AMP))
            frames += int(x * 32767).to_bytes(2, "little", signed=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(frames))


def ringtone():
    """Spark: the four-note spark motif (A CS E A'), answered softly, over an A pad. ~16 s."""
    motif = [A4, CS5, E5, A5]
    events, pads = [], []
    for rep in range(4):                      # 4 bars of ~4 s
        t0 = rep * 4.0
        for i, f in enumerate(motif):
            events.append((t0 + i * 0.5, f, 2.2, 0.9 if rep % 2 == 0 else 0.7))
        # the soft answer, an octave down, off the beat
        for i, f in enumerate(motif):
            events.append((t0 + 2.3 + i * 0.4, f / 2, 1.8, 0.35))
        pads.append((t0, A2, 4.2, 0.5))
        pads.append((t0 + 2.0, E5 / 4, 2.4, 0.22))
    return render(16.0, events, pads)


def notification():
    """Glint: a two-note rising chime (E A'). ~1.3 s."""
    events = [(0.0, E5, 0.9, 0.9), (0.18, A5, 1.1, 0.8)]
    return render(1.3, events)


def alarm():
    """Dawnrise: a brighter rising arpeggio that repeats and grows. ~12 s."""
    run = [A4, B4, CS5, E5, A5, CS6]
    events, pads = [], []
    for rep in range(6):                      # 6 rises of 2 s
        t0 = rep * 2.0
        lvl = 0.55 + 0.07 * rep
        for i, f in enumerate(run):
            events.append((t0 + i * 0.22, f, 1.0, lvl))
        events.append((t0 + 1.5, A5, 0.9, lvl))
        pads.append((t0, A3, 2.1, 0.3))
    return render(12.0, events, pads)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", required=True, help="writes <out-dir>/{ringtones,notifications,alarms}/*.wav")
    a = ap.parse_args()
    for sub, name, fn in (("ringtones", "Spark", ringtone),
                          ("notifications", "Glint", notification),
                          ("alarms", "Dawnrise", alarm)):
        d = os.path.join(a.out_dir, sub)
        os.makedirs(d, exist_ok=True)
        left, right = fn()
        out = os.path.join(d, name + ".wav")
        write_wav(out, left, right)
        print(f"{out}: {len(left) / RATE:.1f} s, {os.path.getsize(out)} bytes")


if __name__ == "__main__":
    main()
