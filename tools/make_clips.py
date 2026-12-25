"""Makes the clips for try_speech.py: python tools/make_clips.py <folder>

Real people reading aloud come from Google's FLEURS set. The short commands are spoken by
Meta's MMS voices, because no set of recorded laptop commands in Malayalam exists. A real
voice in a real room will do worse than these clean clips.
Only this test needs: pip install torch transformers scipy
"""

import io
import sys
import tarfile
import urllib.request
import wave
from pathlib import Path

import numpy as np
from scipy.io import wavfile

COMMANDS = {
    "en": ["open chrome", "search youtube for sql joins", "set volume to forty", "take a screenshot", "open my downloads folder",
           "pause the music", "open visual studio code", "what time is it"],
    "ml": ["ക്രോം തുറക്കൂ", "യൂട്യൂബ് തുറക്കൂ", "ശബ്ദം കൂട്ടൂ", "ശബ്ദം കുറയ്ക്കൂ", "സ്ക്രീൻഷോട്ട് എടുക്കൂ", "പാട്ട് നിർത്തൂ",
           "ഡൗൺലോഡ്സ് ഫോൾഡർ തുറക്കൂ", "സമയം എത്രയായി", "വാട്സാപ്പ് തുറക്കൂ", "നോട്ട്പാഡ് തുറക്കൂ"],
}
FLEURS = "https://huggingface.co/datasets/google/fleurs/resolve/main/data/{}/"
HOW_MANY = 25


def read_aloud(folder, language, config):
    """The first clips of the set. The big file is read as a stream and dropped once there are enough."""
    with urllib.request.urlopen(FLEURS.format(config) + "dev.tsv", timeout=60) as reply:
        rows = [line.split("\t") for line in reply.read().decode("utf-8").splitlines()]
    words = {row[1]: row[3] for row in rows if len(row) > 3}
    with urllib.request.urlopen(FLEURS.format(config) + "audio/dev.tar.gz", timeout=60) as reply:
        done = 0
        with tarfile.open(fileobj=reply, mode="r|gz") as clips:
            for entry in clips:
                name = Path(entry.name).name
                if entry.isfile() and name in words:
                    save(folder / f"{language}-read-{done:02}.wav", *sound_of(clips.extractfile(entry).read()))
                    (folder / f"{language}-read-{done:02}.txt").write_text(words[name], "utf-8")
                    done += 1
                    if done == HOW_MANY:
                        return


def sound_of(data):
    rate, sound = wavfile.read(io.BytesIO(data))
    return rate, sound / 32768 if sound.dtype == np.int16 else sound


def save(path, rate, sound):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes((np.clip(sound, -1, 1) * 32767).astype(np.int16).tobytes())


def main():
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for language, config in (("en", "en_us"), ("ml", "ml_in")):
        read_aloud(folder, language, config)

    import torch
    from transformers import AutoTokenizer, VitsModel
    for language, voice in (("en", "facebook/mms-tts-eng"), ("ml", "facebook/mms-tts-mal")):
        model, tokenizer = VitsModel.from_pretrained(voice), AutoTokenizer.from_pretrained(voice)
        for i, words in enumerate(COMMANDS[language]):
            torch.manual_seed(1)
            with torch.no_grad():
                sound = model(**tokenizer(words, return_tensors="pt")).waveform[0].numpy()
            save(folder / f"{language}-command-{i:02}.wav", model.config.sampling_rate, sound)
            (folder / f"{language}-command-{i:02}.txt").write_text(words, "utf-8")


if __name__ == "__main__":
    main()
