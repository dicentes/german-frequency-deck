#!/usr/bin/env python3
"""
German Frequency Anki Deck Builder
Builds an Anki deck from the top 1000 most common German words.
"""

import os
import sys
import re
import time
import json
import subprocess
import requests
import genanki
import logging
from pathlib import Path

# --- Configuration ---
ELEVENLABS_API_KEY = "sk_ed3676527c522f5e86ab0fc44da3343195369bfe4d7da30b"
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

# --- Logging ---
logging.basicConfig(
    filename="errors.log",
    level=logging.WARNING,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger("german_deck")

console = logging.StreamHandler(sys.stdout)
console.setLevel(logging.INFO)
console.setFormatter(logging.Formatter("%(message)s"))
logger.addHandler(console)
logger.setLevel(logging.INFO)

# --- Words to exclude ---
EXCLUDED_WORDS = {
    # Proper nouns
    "peter", "john", "michael", "thomas", "david", "james", "george",
    "paul", "jack", "harry", "charlie", "sam", "tom", "ben", "max",
    "frank", "bob", "joe", "bill", "jim", "mike", "chris", "alex",
    "maria", "anna", "sarah", "lisa", "laura", "emma", "julia",
    "berlin", "hamburg", "münchen", "frankfurt", "deutschland",
    "europa", "amerika", "paris", "london", "rom",
    "jesus", "gott", "christmas", "halloween",
    "johnny", "rachel", "randy", "earl", "york",
    # OCR artifacts (lowercase L instead of capital I)
    "lch", "lhr", "lhre", "lhren", "lhnen", "lhrer", "lhrem",
    # Old/duplicate spellings
    "daß", "muß",
    # Pure English words
    "new", "by", "the",
    # Symbols
    "#",
    # Interjections with little learning value
    "ok", "oh", "hey", "wow", "uh", "hm", "ha", "ah", "eh",
    "nah", "aha", "huh", "shh", "pst", "hmm", "uhm", "ähm",
    "he", "hi", "äh", "tja", "naja", "yeah",
    # Contractions too short/informal for cards
    "hab's", "gibt's", "war's", "wär's", "du's", "hab'", "'nen", "'n", "'ne",
    # Profanity
    "scheiße", "arsch", "arschloch", "scheiß", "verdammte",
    # English family terms (not standard German)
    "dad", "mom", "daddy",
    # Titles
    "dr", "mr", "mrs", "ms", "sir",
}

# --- Anki Model & Deck ---
MODEL_ID = 1607392319
DECK_ID = 2059400110

anki_model = genanki.Model(
    MODEL_ID,
    "German Frequency Model",
    fields=[
        {"name": "Word"},
        {"name": "WordAudio"},
        {"name": "SentenceAudio"},
        {"name": "Definition"},
        {"name": "SentenceTranslation"},
        {"name": "ExampleSentence"},
    ],
    templates=[
        {
            "name": "Card 1",
            "qfmt": "{{WordAudio}}{{SentenceAudio}}",
            "afmt": '{{FrontSide}}<hr id="answer"><b>{{Word}}</b><br><br>{{Definition}}<br><br><i>{{ExampleSentence}}</i><br>{{SentenceTranslation}}',
        },
    ],
    css="""
    .card {
        font-family: Arial, sans-serif;
        font-size: 20px;
        text-align: center;
        color: #333;
        background-color: #fafafa;
        padding: 20px;
    }
    b { font-size: 28px; color: #1a1a2e; }
    i { color: #555; }
    hr { border: 1px solid #ddd; }
    """,
)


# --- Load word data from JSON ---
def load_word_data():
    """Load word definitions/sentences/translations from JSON file."""
    with open(WORD_DATA_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


# --- Fetch frequency list ---
def fetch_frequency_list():
    """Fetch and parse the German frequency list from Wiktionary."""
    logger.info("Fetching frequency list from Wiktionary...")
    headers = {"User-Agent": "Mozilla/5.0 AnkiDeckBuilder/1.0"}
    resp = requests.get(WIKTIONARY_URL, headers=headers, timeout=30)
    resp.raise_for_status()

    pattern = r"(\d+)\s+<a[^>]*>([^<]+)</a>"
    matches = re.findall(pattern, resp.text)

    word_map = {}
    for freq_str, word in matches:
        freq = int(freq_str)
        lower = word.lower()
        if lower not in word_map or freq > word_map[lower][0]:
            word_map[lower] = (freq, word)

    sorted_words = sorted(word_map.items(), key=lambda x: x[1][0], reverse=True)

    filtered = []
    for lower, (freq, original) in sorted_words:
        if lower in EXCLUDED_WORDS:
            continue
        filtered.append((lower, freq))

    logger.info(f"Parsed {len(filtered)} unique words (after filtering)")
    return filtered


# --- Audio utilities ---
def prepend_silence(audio_path, silence_ms=500):
    """Prepend silence to an MP3 file using ffmpeg adelay filter."""
    try:
        tmp = audio_path.with_suffix(".tmp.mp3")
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-i", str(audio_path),
                "-af", f"adelay={silence_ms}|{silence_ms}",
                "-ab", "128k",
                str(tmp),
            ],
            capture_output=True, timeout=15,
        )
        if tmp.exists() and tmp.stat().st_size > 0:
            tmp.replace(audio_path)
            return True
        else:
            tmp.unlink(missing_ok=True)
            return False
    except Exception as e:
        logger.warning(f"Failed to prepend silence to {audio_path}: {e}")
        return False


# --- ElevenLabs TTS ---
def generate_audio(text, voice_id, output_path, retries=3):
    """Generate audio via ElevenLabs TTS. Returns True on success."""
    headers = {
        "xi-api-key": ELEVENLABS_API_KEY,
        "Content-Type": "application/json",
    }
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
                headers=headers,
                json=payload,
                timeout=30,
            )
            if resp.status_code == 200:
                with open(output_path, "wb") as f:
                    f.write(resp.content)
                return True
            else:
                logger.warning(
                    f"TTS attempt {attempt+1} failed for '{text}': {resp.status_code} {resp.text[:200]}"
                )
        except Exception as e:
            logger.warning(f"TTS attempt {attempt+1} error for '{text}': {e}")
        if attempt < retries - 1:
            time.sleep(2 ** attempt)
    logger.error(f"TTS failed after {retries} attempts for '{text}'")
    return False


def check_elevenlabs_credits():
    """Check remaining ElevenLabs credits. Returns remaining chars or None."""
    try:
        headers = {"xi-api-key": ELEVENLABS_API_KEY}
        resp = requests.get(
            "https://api.elevenlabs.io/v1/user/subscription",
            headers=headers,
            timeout=10,
        )
        if resp.status_code == 200:
            data = resp.json()
            remaining = data.get("character_limit", 0) - data.get("character_count", 0)
            return remaining
    except Exception as e:
        logger.warning(f"Could not check credits: {e}")
    return None


# --- Build cards ---
def build_cards(words, word_data, start_rank=1):
    """
    Build Anki cards for the given words.
    words: list of (word, freq) tuples
    word_data: dict from JSON with definitions/sentences
    Returns: (list of genanki.Note, list of media_files, list of card_summaries, error_count)
    """
    notes = []
    media_files = []
    summaries = []
    error_count = 0
    cards_created = 0

    for i, (word, freq) in enumerate(words):
        rank = start_rank + i
        voice_id = VOICE_IDS[(rank - 1) % len(VOICE_IDS)]

        # Look up word data
        entry = word_data.get(word)
        if entry is None:
            logger.error(f"Rank {rank}: No data for '{word}', skipping")
            error_count += 1
            continue

        definition = entry["def"]
        example_sentence = entry["ex"]
        sentence_translation = entry["tr"]

        # Generate audio files
        word_audio_file = AUDIO_DIR / f"{rank}_word.mp3"
        sentence_audio_file = AUDIO_DIR / f"{rank}_sentence.mp3"

        word_audio_ok = generate_audio(word, voice_id, word_audio_file)
        if word_audio_ok:
            prepend_silence(word_audio_file, 500)
        sentence_audio_ok = generate_audio(example_sentence, voice_id, sentence_audio_file)

        # Build card fields
        word_audio_tag = f"[sound:{rank}_word.mp3]" if word_audio_ok else ""
        sentence_audio_tag = f"[sound:{rank}_sentence.mp3]" if sentence_audio_ok else ""

        if not word_audio_ok:
            error_count += 1
        if not sentence_audio_ok:
            error_count += 1

        note = genanki.Note(
            model=anki_model,
            fields=[
                word,
                word_audio_tag,
                sentence_audio_tag,
                definition,
                sentence_translation,
                example_sentence,
            ],
        )
        notes.append(note)

        if word_audio_ok:
            media_files.append(str(word_audio_file))
        if sentence_audio_ok:
            media_files.append(str(sentence_audio_file))

        cards_created += 1
        summaries.append({
            "rank": rank,
            "word": word,
            "example": example_sentence,
            "definition": definition,
            "translation": sentence_translation,
        })

        # Progress check every 50 words
        if cards_created % 50 == 0:
            credits = check_elevenlabs_credits()
            credit_str = str(credits) if credits is not None else "unknown"
            logger.info(f"[Progress: {cards_created}/{len(words)} words complete | ElevenLabs credits remaining: {credit_str}]")

        # Small delay to avoid rate limiting
        time.sleep(0.1)

    return notes, media_files, summaries, error_count


def package_deck(notes, media_files, output_file, deck_name="German Frequency Deck (Top 1000)"):
    """Package notes into an Anki .apkg file."""
    deck = genanki.Deck(DECK_ID, deck_name)
    for note in notes:
        deck.add_note(note)
    package = genanki.Package(deck)
    package.media_files = media_files
    package.write_to_file(output_file)
    logger.info(f"Deck saved to {output_file} with {len(notes)} cards and {len(media_files)} audio files")


# --- Main ---
def main():
    """Build the full deck."""
    word_data = load_word_data()
    logger.info(f"Loaded {len(word_data)} word entries from {WORD_DATA_FILE}")

    words = fetch_frequency_list()
    logger.info(f"Total words available: {len(words)}")

    # Only process words we have data for, up to 1000
    processable = [(w, f) for w, f in words if w in word_data]
    logger.info(f"Words with data available: {len(processable)}")
    processable = processable[:1000]

    logger.info(f"\n=== Building full deck: {len(processable)} cards ===")

    notes, media, summaries, errors = build_cards(processable, word_data, start_rank=1)
    package_deck(notes, media, "german_frequency_deck.apkg")

    # Final summary
    credits = check_elevenlabs_credits()
    print("\n" + "=" * 70)
    print("FINAL SUMMARY")
    print("=" * 70)
    print(f"Total cards created: {len(notes)}")
    print(f"Total audio files: {len(media)}")
    print(f"Total errors: {errors}")
    if credits is not None:
        print(f"ElevenLabs credits remaining: {credits}")
    print(f"Output: german_frequency_deck.apkg")
    print("=" * 70)


if __name__ == "__main__":
    main()
