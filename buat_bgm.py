"""Generate a gentle procedural MIDI background track and render it to WAV.

Requirements:
  - Python package: mido (pip install mido)
  - FluidSynth command-line executable
  - A General MIDI SoundFont (.sf2); set SOUNDFONT to its path if it is not
    installed in one of the common system locations below.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import mido


# A calm, repeating fantasy progression in A minor.
CHORDS = [
    (45, 48, 52, 57),  # Am
    (41, 45, 48, 53),  # F
    (36, 40, 43, 48),  # C
    (43, 47, 50, 55),  # G
]
MELODY = [69, 72, 76, 79, 76, 72, 69, 67, 69, 72, 76, 81, 79, 76, 72, 71]


def _add_note(events, start, end, note, velocity, channel, ticks_per_beat, tempo_us):
    start_tick = round(mido.second2tick(start, ticks_per_beat, tempo_us))
    end_tick = round(mido.second2tick(end, ticks_per_beat, tempo_us))
    events.append((start_tick, 1, mido.Message("note_on", channel=channel, note=note, velocity=velocity)))
    events.append((end_tick, 0, mido.Message("note_off", channel=channel, note=note, velocity=0)))


def buat_file_midi(nama_file, durasi_detik=60, tempo=105):
    """Create a mellow, looping fantasy accompaniment MIDI file."""
    if durasi_detik <= 0:
        raise ValueError("durasi_detik harus lebih besar dari 0")
    if tempo <= 0:
        raise ValueError("tempo harus lebih besar dari 0")

    midi = mido.MidiFile(ticks_per_beat=480)
    tempo_us = mido bpm2tempo(tempo)
    beat_seconds = 60.0 / tempo
    bar_seconds = beat_seconds * 4

    tempo_track = mido.MidiTrack()
    tempo_track.append(mido.MetaMessage("set_tempo", tempo=tempo_us, time=0))
    tempo_track.append(mido.MetaMessage("end_of_track", time=0))
    midi.tracks.append(tempo_track)

    pad_track = mido.MidiTrack()
    pad_track.append(mido.MetaMessage("track_name", name="Soft fantasy pads", time=0))
    pad_track.append(mido.Message("program_change", channel=0, program=48, time=0))  # strings
    pad_events = []
    bar = 0
    while bar * bar_seconds < durasi_detik:
        start = bar * bar_seconds
        end = min(start + bar_seconds * 0.96, durasi_detik)
        for note in CHORDS[bar % len(CHORDS)]:
            _add_note(pad_events, start, end, note, 42, 0, midi.ticks_per_beat, tempo_us)
        bar += 1
    _append_sorted_events(pad_track, pad_events)
    midi.tracks.append(pad_track)

    melody_track = mido.MidiTrack()
    melody_track.append(mido.MetaMessage("track_name", name="Gentle bell melody", time=0))
    melody_track.append(mido.Message("program_change", channel=1, program=10, time=0))  # music box
    melody_events = []
    eighth = beat_seconds / 2
    step = 0
    while step * eighth < durasi_detik:
        start = step * eighth
        # Leave space between notes for a soft, unhurried feel.
        end = min(start + eighth * 0.72, durasi_detik)
        note = MELODY[step % len(MELODY)]
        _add_note(melody_events, start, end, note, 35, 1, midi.ticks_per_beat, tempo_us)
        step += 1
    _append_sorted_events(melody_track, melody_events)
    midi.tracks.append(melody_track)

    midi.save(str(nama_file))
    return str(nama_file)


def _append_sorted_events(track, events):
    # Put note-offs before note-ons at the same tick to avoid stuck/retriggered notes.
    events.sort(key=lambda item: (item[0], item[1]))
    previous_tick = 0
    for tick, _priority, message in events:
        message.time = max(0, tick - previous_tick)
        track.append(message)
        previous_tick = tick
    track.append(mido.MetaMessage("end_of_track", time=0))


def _cari_soundfont():
    configured = os.environ.get("SOUNDFONT")
    candidates = [configured] if configured else []
    candidates.extend([
        "/usr/share/sounds/sf2/default-GM.sf2",
        "/usr/share/sounds/sf2/FluidR3_GM.sf2",
        "/usr/share/soundfonts/default.sf2",
        "/usr/share/soundfonts/FluidR3_GM.sf2",
        "/usr/local/share/soundfonts/default.sf2",
    ])
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(Path(candidate).expanduser())
    raise FileNotFoundError(
        "SoundFont .sf2 tidak ditemukan. Pasang SoundFont General MIDI atau "
        "atur variabel lingkungan SOUNDFONT ke path file .sf2."
    )


def konversi_midi_ke_wav(file_midi, file_wav, durasi_detik=None):
    """Render MIDI to WAV using the FluidSynth CLI and a General MIDI SoundFont."""
    fluidsynth = shutil.which("fluidsynth")
    if not fluidsynth:
        raise RuntimeError("Perintah 'fluidsynth' tidak ditemukan; instal FluidSynth terlebih dahulu.")

    soundfont = _cari_soundfont()
    output = Path(file_wav)
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        fluidsynth, "-ni", "-g", "0.7", "-r", "44100", "-F", str(output),
        soundfont, str(file_midi),
    ]
    try:
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    except subprocess.CalledProcessError as exc:
        output.unlink(missing_ok=True)
        details = (exc.stderr or "").strip()
        raise RuntimeError(f"FluidSynth gagal merender MIDI: {details}") from exc

    # The generated MIDI is already arranged for the requested duration. This
    # parameter is retained for compatibility with the video generator API.
    return str(output)
