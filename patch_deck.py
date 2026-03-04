#!/usr/bin/env python3
"""
Patch specific cards in the German Frequency Anki Deck.

Usage:
    python patch_deck.py word1 word2 word3 ...

Example:
    python patch_deck.py gehen machen sprechen

This will:
1. Look up the current data for each word in word_data_all.json
2. Regenerate only the audio files for those words
3. Rebuild the full .apkg deck using existing audio for everything else

Saves ~40k ElevenLabs credits vs a full rebuild.
"""

import sys
import json
import re
import time
import subprocess
import requests
import genanki
from pathlib import Path

# --- Configuration ---
ELEVENLABS_API_KEY_ENV = "ELEVENLABS_API_KEY"
VOICE_IDS = [
    "PhufIH7nYh2Up1uej6aY",
    "JiW03c2Gt43XNUQAumRP",
    "rKiu7lQ4c5P3az3745s3",
    "dCnu06FiOZma2KVNUoPZ",
    "Qy4b2JlSGxY7I9M9Bqxb",
]
TTS_MODEL = "eleven_multilingual_v2"
WIKTIONARY_URL = "https://en.wiktionary.org/wiki/User:Matthias_Buchmeier/German_frequency_list-1-5000"
WORD_DATA_FILE = Path("word_data_all.json")
AUDIO_DIR = Path("audio")
AUDIO_DIR.mkdir(exist_ok=True)

# Same exclusion list as build_deck.py
EXCLUDED_WORDS = {
    "peter","john","michael","thomas","david","james","george",
    "paul","jack","harry","charlie","sam","tom","ben","max",
    "frank","bob","joe","bill","jim","mike","chris","alex",
    "maria","anna","sarah","lisa","laura","emma","julia",
    "berlin","hamburg","münchen","frankfurt","deutschland",
    "europa","amerika","paris","london","rom",
    "jesus","gott","christmas","halloween",
    "johnny","rachel","randy","earl","york",
    "lch","lhr","lhre","lhren","lhnen","lhrer","lhrem",
    "daß","muß","new","by","the","#",
    "ok","oh","hey","wow","uh","hm","ha","ah","eh",
    "nah","aha","huh","shh","pst","hmm","uhm","ähm",
    "he","hi","äh","tja","naja","yeah",
    "hab's","gibt's","war's","wär's","du's","hab'","'nen","'n","'ne",
    "scheiße","arsch","arschloch","scheiß","verdammte",
    "dad","mom","daddy","dr","mr","mrs","ms","sir",
}

# Cards to skip entirely
SKIP_WORDS = {"an"}

MODEL_ID = 1607392319
DECK_ID = 2059400110


def get_api_key():
    """Get ElevenLabs API key from environment or prompt."""
    import os
    key = os.environ.get(ELEVENLABS_API_KEY_ENV, "").strip()
    if not key:
        key = input("Enter your ElevenLabs API key: ").strip()
    if not key:
        print("Error: No API key provided.")
        sys.exit(1)
    return key


def fetch_frequency_list():
    """Fetch and parse the frequency list (same logic as build_deck.py)."""
    print("Fetching frequency list from Wiktionary...")
    resp = requests.get(
        WIKTIONARY_URL,
        headers={"User-Agent": "Mozilla/5.0 AnkiDeckBuilder/1.0"},
        timeout=30,
    )
    resp.raise_for_status()
    matches = re.findall(r"(\d+)\s+<a[^>]*>([^<]+)</a>", resp.text)
    word_map = {}
    for freq_str, word in matches:
        freq = int(freq_str)
        lower = word.lower()
        if lower not in word_map or freq > word_map[lower][0]:
            word_map[lower] = (freq, word)
    sorted_words = sorted(word_map.items(), key=lambda x: x[1][0], reverse=True)
    return [(lower, freq) for lower, (freq, _) in sorted_words if lower not in EXCLUDED_WORDS]


def prepend_silence(audio_path, silence_ms=500):
    """Prepend silence to an MP3 file using ffmpeg adelay filter."""
    try:
        tmp = audio_path.with_suffix(".tmp.mp3")
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(audio_path),
             "-af", f"adelay={silence_ms}|{silence_ms}",
             "-ab", "128k", str(tmp)],
            capture_output=True, timeout=15,
        )
        if tmp.exists() and tmp.stat().st_size > 0:
            tmp.replace(audio_path)
            return True
        tmp.unlink(missing_ok=True)
    except Exception as e:
        print(f"  Warning: silence prepend failed for {audio_path}: {e}")
    return False


def generate_audio(text, voice_id, output_path, api_key, retries=3):
    """Generate audio via ElevenLabs TTS."""
    headers = {"xi-api-key": api_key, "Content-Type": "application/json"}
    payload = {
        "text": text,
        "model_id": TTS_MODEL,
        "language_code": "de",
        "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
    }
    for attempt in range(retries):
        try:
            resp = requests.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
                headers=headers, json=payload, timeout=30,
            )
            if resp.status_code == 200:
                with open(output_path, "wb") as f:
                    f.write(resp.content)
                return True
            print(f"  TTS attempt {attempt+1} failed: {resp.status_code}")
        except Exception as e:
            print(f"  TTS attempt {attempt+1} error: {e}")
        if attempt < retries - 1:
            time.sleep(2 ** attempt)
    return False


def main():
    if len(sys.argv) < 2:
        print("Usage: python patch_deck.py word1 word2 word3 ...")
        print("Example: python patch_deck.py gehen machen sprechen")
        sys.exit(1)

    patch_words = set(w.lower() for w in sys.argv[1:])
    api_key = get_api_key()

    # Load word data
    word_data = json.load(open(WORD_DATA_FILE, encoding="utf-8"))

    # Validate patch words exist in data
    for w in patch_words:
        if w not in word_data:
            print(f"Error: '{w}' not found in {WORD_DATA_FILE}")
            sys.exit(1)

    # Build the full word list (same order as original build)
    all_words = fetch_frequency_list()
    processable = [(w, f) for w, f in all_words if w in word_data][:1000]

    # Find ranks for patch words
    word_to_rank = {}
    for i, (w, f) in enumerate(processable):
        if w in patch_words:
            word_to_rank[w] = i + 1

    missing = patch_words - set(word_to_rank.keys())
    if missing:
        print(f"Warning: these words weren't found in the deck word list: {missing}")

    # Regenerate audio only for patched words
    print(f"\nRegenerating audio for {len(word_to_rank)} words...")
    for word, rank in sorted(word_to_rank.items(), key=lambda x: x[1]):
        voice_id = VOICE_IDS[(rank - 1) % len(VOICE_IDS)]
        entry = word_data[word]

        word_audio = AUDIO_DIR / f"{rank}_word.mp3"
        sent_audio = AUDIO_DIR / f"{rank}_sentence.mp3"

        print(f"  [{rank}] {word}")
        ok1 = generate_audio(word, voice_id, word_audio, api_key)
        if ok1:
            prepend_silence(word_audio, 500)
            print(f"       word audio: OK")
        else:
            print(f"       word audio: FAILED")

        ok2 = generate_audio(entry["ex"], voice_id, sent_audio, api_key)
        print(f"       sentence audio: {'OK' if ok2 else 'FAILED'}")

    # Rebuild the full deck with all existing + patched audio
    print(f"\nRebuilding deck...")
    anki_model = genanki.Model(
        MODEL_ID, "German Frequency Model",
        fields=[
            {"name": "Word"}, {"name": "WordAudio"}, {"name": "SentenceAudio"},
            {"name": "Definition"}, {"name": "SentenceTranslation"}, {"name": "ExampleSentence"},
        ],
        templates=[{
            "name": "Card 1",
            "qfmt": "{{WordAudio}}{{SentenceAudio}}",
            "afmt": '{{FrontSide}}<hr id="answer"><b>{{Word}}</b><br><br>{{Definition}}<br><br><i>{{ExampleSentence}}</i><br>{{SentenceTranslation}}',
        }],
        css="""
        .card { font-family: Arial, sans-serif; font-size: 20px; text-align: center; color: #333; background-color: #fafafa; padding: 20px; }
        b { font-size: 28px; color: #1a1a2e; }
        i { color: #555; }
        hr { border: 1px solid #ddd; }
        """,
    )

    deck = genanki.Deck(DECK_ID, "German Frequency Deck (Top 1000)")
    media_files = []
    card_count = 0

    for i, (word, freq) in enumerate(processable):
        rank = i + 1
        if word in SKIP_WORDS:
            continue
        entry = word_data[word]

        word_audio = AUDIO_DIR / f"{rank}_word.mp3"
        sent_audio = AUDIO_DIR / f"{rank}_sentence.mp3"
        word_tag = f"[sound:{rank}_word.mp3]" if word_audio.exists() else ""
        sent_tag = f"[sound:{rank}_sentence.mp3]" if sent_audio.exists() else ""

        note = genanki.Note(
            model=anki_model,
            fields=[word, word_tag, sent_tag, entry["def"], entry["tr"], entry["ex"]],
        )
        deck.add_note(note)
        if word_audio.exists():
            media_files.append(str(word_audio))
        if sent_audio.exists():
            media_files.append(str(sent_audio))
        card_count += 1

    pkg = genanki.Package(deck)
    pkg.media_files = media_files
    pkg.write_to_file("german_frequency_deck.apkg")

    print(f"\nDone!")
    print(f"  Cards: {card_count}")
    print(f"  Audio files: {len(media_files)}")
    print(f"  Patched words: {', '.join(sorted(word_to_rank.keys()))}")
    print(f"  Output: german_frequency_deck.apkg")


if __name__ == "__main__":
    main()
