# German Frequency Deck (Top 1000)

An Anki deck of the ~960 most common German words, built from the [Wiktionary German frequency list](https://en.wiktionary.org/wiki/User:Matthias_Buchmeier/German_frequency_list-1-5000).

Each card plays audio of the word and an example sentence, then reveals the English definition and translation on the back.

## Download

Grab the latest `.apkg` file from [Releases](../../releases) and import it into Anki.

## Contributing

The card content lives in **`word_data_all.json`**. Each entry looks like:

```json
"gehen": {
  "def": "Verb meaning 'to go' or 'to walk'.",
  "ex": "Wir gehen jeden Abend spazieren.",
  "tr": "We go for a walk every evening."
}
```

To suggest a fix or improvement:

1. Fork this repo
2. Edit `word_data_all.json` (fix a definition, improve an example sentence, correct a translation)
3. Open a pull request describing what you changed and why

### What makes a good edit?
- **Definitions**: Concise (1-2 sentences), covering the primary meaning and part of speech
- **Example sentences**: Natural, conversational German, 5-15 words, no profanity or obscure slang
- **Translations**: Accurate, natural English

## Building the deck yourself

Requires Python 3.10+ and an [ElevenLabs](https://elevenlabs.io) API key (Starter plan or above).

```bash
pip install genanki requests
export ELEVENLABS_API_KEY="your-key-here"
python build_deck.py
```

Audio is generated via ElevenLabs TTS (`eleven_multilingual_v2` model, German language). The build processes ~960 words and takes about 45 minutes due to API rate limits. Expect to use ~40,000 characters of ElevenLabs credit.

### Patching specific cards

To regenerate audio for just a few words (e.g. after merging a PR that fixes definitions), use the patch script instead of a full rebuild:

```bash
python patch_deck.py gehen machen sprechen
```

This regenerates audio only for the listed words, then rebuilds the `.apkg` using existing audio for everything else. Fixes 3 words for ~500 characters instead of 40,000.

## Card structure

- **Front**: Word audio (with 500ms lead-in silence) → Example sentence audio
- **Back**: German word, English definition, German example sentence, English translation

Five ElevenLabs voices rotate across cards for variety.

## License

The word frequency data is from Wiktionary (CC BY-SA). Card definitions and example sentences are original content.
