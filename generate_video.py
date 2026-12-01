"""Render one of the stories in stories.json as a narrated subtitled MP4.

Install Python dependencies with: pip install edge-tts mido
Also install FFmpeg (including ffprobe), FluidSynth, and a General MIDI .sf2
SoundFont. Set SOUNDFONT=/path/to/soundfont.sf2 when needed.

Examples:
  python generate_video.py --story 0 --mode shorts
  python generate_video.py --story 2 --mode regular
"""

import argparse
import asyncio
import json
import os
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

import edge_tts
from buat_bgm import buat_file_midi, konversi_midi_ke_wav

VOICE_EN = "en-US-AnaNeural"
POLLINATIONS_BASE_URL = "https://image.pollinations.ai/prompt/"


def jalankan(cmd):
    """Run a command and show its output if it fails, rather than hiding errors."""
    subprocess.run(cmd, check=True)


def dapatkan_durasi_audio(file_audio):
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(file_audio)
    ]
    hasil = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
    return float(hasil.stdout.strip())


def unduh_gambar(prompt, output_path, lebar, tinggi):
    prompt_encoded = urllib.parse.quote(prompt.strip(), safe="")
    params = urllib.parse.urlencode({
        "width": lebar,
        "height": tinggi,
        "nologo": "true",
        "model": "flux",
    })
    # Pollinations' image endpoint requires /prompt/ before the encoded prompt.
    url = f"{POLLINATIONS_BASE_URL}{prompt_encoded}?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(output_path, "wb") as image:
        image.write(resp.read())
    if os.path.getsize(output_path) == 0:
        raise RuntimeError(f"Pollinations mengembalikan gambar kosong untuk {output_path}")


async def buat_narasi(teks, output_mp3):
    komunikasi = edge_tts.Communicate(teks.strip(), VOICE_EN, rate="-5%")
    await komunikasi.save(output_mp3)


def format_waktu_srt(detik):
    total_ms = max(0, round(detik * 1000))
    jam, sisa = divmod(total_ms, 3_600_000)
    menit, sisa = divmod(sisa, 60_000)
    detik_bulat, milidetik = divmod(sisa, 1000)
    return f"{jam:02d}:{menit:02d}:{detik_bulat:02d},{milidetik:03d}"


def escape_filter_path(path):
    """Escape paths for FFmpeg's subtitles filter (including Windows drive colons)."""
    value = str(Path(path).resolve()).replace("\\", "/")
    return value.replace(":", r"\:").replace("'", r"\'").replace(",", r"\,").replace("[", r"\[").replace("]", r"\]")


async def proses_cerita(indeks_cerita=0, mode="shorts", stories_path="stories.json"):
    if mode not in ("shorts", "regular"):
        raise ValueError("mode harus 'shorts' atau 'regular'")

    with open(stories_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    style_lock = data["style_lock"].strip()
    cerita = data["stories"][indeks_cerita]
    story_id = cerita["id"].strip()
    judul = cerita.get("episode_title", cerita["title"]).strip()

    lebar, tinggi = (1080, 1920) if mode == "shorts" else (1920, 1080)
    print(f"[MULAI] Memproses '{judul}' ({lebar}x{tinggi})...")

    daftar_klip = []
    file_sementara = []

    try:
        for scene in cerita["scenes"]:
            idx = scene["scene_number"]
            img_file = f"temp_{story_id}_{idx}.png"
            aud_file = f"temp_{story_id}_{idx}.mp3"
            srt_file = f"temp_{story_id}_{idx}.srt"
            klip_file = f"temp_{story_id}_{idx}.mp4"
            file_sementara.extend([img_file, aud_file, srt_file, klip_file])

            print(f"  -> Adegan {idx}: Mengunduh gambar & membuat suara narasi...")
            full_prompt = f"{scene['visual_prompt'].strip()}, {style_lock}"
            unduh_gambar(full_prompt, img_file, lebar, tinggi)
            await buat_narasi(scene["narration_en"], aud_file)

            durasi = dapatkan_durasi_audio(aud_file) + 0.5
            with open(srt_file, "w", encoding="utf-8") as sf:
                sf.write(f"1\n00:00:00,000 --> {format_waktu_srt(durasi)}\n{scene['subtitle_id'].strip()}\n")

            font_size = 16 if mode == "shorts" else 22
            margin_v = 60 if mode == "shorts" else 35
            subtitle_path = escape_filter_path(srt_file)
            filter_vf = (
                f"zoompan=z='min(zoom+0.0008,1.12)':d={max(1, int(durasi * 30))}:"
                f"s={lebar}x{tinggi}:fps=30,"
                f"subtitles='{subtitle_path}':force_style='FontName=Arial,FontSize={font_size},"
                f"PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,"
                f"Outline=2,Alignment=2,MarginV={margin_v}'"
            )
            cmd_klip = [
                "ffmpeg", "-y", "-loop", "1", "-i", img_file, "-i", aud_file,
                "-vf", filter_vf, "-c:v", "libx264", "-t", str(durasi),
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", klip_file
            ]
            jalankan(cmd_klip)
            daftar_klip.append(klip_file)

        list_txt = f"temp_{story_id}_list.txt"
        video_gabung = f"temp_{story_id}_merged.mp4"
        file_sementara.extend([list_txt, video_gabung])
        with open(list_txt, "w", encoding="utf-8") as lf:
            for klip in daftar_klip:
                lf.write(f"file '{Path(klip).resolve().as_posix()}'\n")

        jalankan([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_txt,
            "-c", "copy", video_gabung
        ])

        total_durasi = int(dapatkan_durasi_audio(video_gabung)) + 2
        midi_file = f"temp_{story_id}.mid"
        wav_file = f"temp_{story_id}.wav"
        file_sementara.extend([midi_file, wav_file])
        buat_file_midi(midi_file, durasi_detik=total_durasi, tempo=105)
        konversi_midi_ke_wav(midi_file, wav_file, durasi_detik=total_durasi)

        output_final = f"hasil_{story_id}_{mode}.mp4"
        jalankan([
            "ffmpeg", "-y", "-i", video_gabung, "-i", wav_file,
            "-filter_complex", "[1:a]volume=0.15[bgm];[0:a][bgm]amix=inputs=2:duration=first[aout]",
            "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", output_final
        ])
        print(f"[SELESAI] Video berhasil dibuat: {output_final}")
        return output_final
    finally:
        for file in file_sementara:
            Path(file).unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Buat video cerita dari stories.json")
    parser.add_argument("--story", type=int, default=0, help="Indeks cerita: 0-4")
    parser.add_argument("--mode", choices=("shorts", "regular"), default="shorts")
    parser.add_argument("--stories", default="stories.json", help="Path ke file stories.json")
    args = parser.parse_args()
    asyncio.run(proses_cerita(indeks_cerita=args.story, mode=args.mode, stories_path=args.stories))
