"""Makes the clips for try_speech.py: python tools/make_clips.py <folder>

Real people reading aloud come from Google's FLEURS set. The short commands are spoken by
Meta's MMS voices, because no set of recorded laptop commands in Malayalam exists. A real
voice in a real room will do worse than these clean clips.
Only this test needs: pip install torch transformers scipy
"""

import json
import sys
import urllib.request
import wave
from pathlib import Path

import numpy as np

COMMANDS = {
    "en": ["open chrome", "search youtube for sql joins", "set volume to forty", "take a screenshot", "open my downloads folder",
           "pause the music", "open visual studio code", "what time is it"],
    "ml": ["ക്രോം തുറക്കൂ", "യൂട്യൂബ് തുറക്കൂ", "ശബ്ദം കൂട്ടൂ", "ശബ്ദം കുറയ്ക്കൂ", "സ്ക്രീൻഷോട്ട് എടുക്കൂ", "പാട്ട് നിർത്തൂ",
           "ഡൗൺലോഡ്സ് ഫോൾഡർ തുറക്കൂ", "സമയം എത്രയായി", "വാട്സാപ്പ് തുറക്കൂ", "നോട്ട്പാഡ് തുറക്കൂ"],
}
ROWS = "https://datasets-server.huggingface.co/rows?dataset=google%2Ffleurs&config={}&split=test&offset=0&length=25"


def main():
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for language, config in (("en", "en_us"), ("ml", "ml_in")):
        try:
            with urllib.request.urlopen(ROWS.format(config), timeout=60) as reply:
                rows = json.load(reply)["rows"]
            for i, row in enumerate(rows):
                urllib.request.urlretrieve(row["row"]["audio"][0]["src"], folder / f"{language}-read-{i:02}.wav")
                (folder / f"{language}-read-{i:02}.txt").write_text(row["row"]["transcription"], "utf-8")
        except (OSError, KeyError) as error:
            print(f"no read-aloud clips for {language}: {error}")

    import torch
    from transformers import AutoTokenizer, VitsModel
    for language, voice in (("en", "facebook/mms-tts-eng"), ("ml", "facebook/mms-tts-mal")):
        model, tokenizer = VitsModel.from_pretrained(voice), AutoTokenizer.from_pretrained(voice)
        for i, words in enumerate(COMMANDS[language]):
            torch.manual_seed(1)
            with torch.no_grad():
                sound = model(**tokenizer(words, return_tensors="pt")).waveform[0].numpy()
            with wave.open(str(folder / f"{language}-command-{i:02}.wav"), "wb") as f:
                f.setnchannels(1)
                f.setsampwidth(2)
                f.setframerate(model.config.sampling_rate)
                f.writeframes((np.clip(sound, -1, 1) * 32767).astype(np.int16).tobytes())
            (folder / f"{language}-command-{i:02}.txt").write_text(words, "utf-8")


if __name__ == "__main__":
    main()
