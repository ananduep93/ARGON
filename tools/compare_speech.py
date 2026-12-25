"""Compares speech models on Malayalam and mixed Malayalam-English: python tools/compare_speech.py <folder> <model> ...

    python tools/compare_speech.py clips --make     makes the clips: 3 Piper voices and 1 MMS voice saying laptop
                                                    requests, and 25 people reading aloud from FLEURS
    python tools/compare_speech.py clips int8 fp32 whisper omni

"int8" and "fp32" also save what the model thought of every sound (logits), to study without the audio.
Only this test needs: pip install piper-tts faster-whisper torch transformers scipy
"""

import json
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from make_clips import read_aloud, save  # noqa: E402
from try_speech import clean, distance, load  # noqa: E402

from assistant.speech import RATE, prepare  # noqa: E402

# How people in Kerala really ask: English names inside Malayalam sentences.
SAID = [
    "ക്രോം തുറക്കൂ", "ക്രോം തുറന്ന് ഇൻഫിനിറ്റി കിറ്റ് എടുക്ക്", "യൂട്യൂബ് ഓപ്പൺ ചെയ്യ്", "വാട്സാപ്പ് തുറക്ക്", "നോട്ട്പാഡ് ഓപ്പൺ ആക്ക്",
    "വി എസ് കോഡ് തുറക്കൂ", "സെറ്റിംഗ്സ് എടുക്ക്", "ഡൗൺലോഡ്സ് ഫോൾഡർ തുറക്ക്", "ശബ്ദം കൂട്ട്", "വോളിയം കുറയ്ക്ക്", "സ്ക്രീൻഷോട്ട് എടുക്ക്",
    "പാട്ട് നിർത്ത്", "അടുത്ത പാട്ട് വെക്ക്", "സമയം എത്രയായി", "ബാറ്ററി എത്രയുണ്ട്", "ജിമെയിൽ തുറക്കാമോ", "ഗിറ്റ്ഹബ്ബ് തുറക്ക്",
    "ഇൻസ്റ്റാഗ്രാം എടുക്ക്", "യൂട്യൂബിൽ എസ് ക്യു എൽ ജോയിൻസ് സെർച്ച് ചെയ്യ്", "വാട്സാപ്പിൽ അരുണിന് ഞാൻ ലേറ്റ് ആകും എന്ന് മെസ്സേജ് അയക്ക്",
    "നോട്ട്പാഡ് തുറന്ന് ഹലോ എന്ന് ടൈപ്പ് ചെയ്യ്", "ബ്ലൂടൂത്ത് ഓൺ ആക്ക്", "നാളത്തെ ക്ലാസ്സിന്റെ നോട്ട്സ് പിഡിഎഫ് ഓപ്പൺ ചെയ്യ്", "ചാറ്റ് ജിപിടി തുറക്ക്",
]
PIPER = "https://huggingface.co/rhasspy/piper-voices/resolve/main/ml/ml_IN/{0}/medium/ml_IN-{0}-medium.onnx"
MALAYALAM = "OpenVoiceOS/ai4bharat-indicconformer-ml-onnx"


def make(folder):
    from piper import PiperVoice
    folder.mkdir(parents=True, exist_ok=True)
    read_aloud(folder, "ml", "ml_in")
    for name in ("meera", "arjun", "google"):
        path = folder / f"{name}.onnx"
        for ending in ("", ".json"):
            urllib.request.urlretrieve(PIPER.format(name) + ending, str(path) + ending)
        voice = PiperVoice.load(str(path))
        for i, words in enumerate(SAID):
            sound = np.concatenate([part.audio_float_array for part in voice.synthesize(words)])
            put(folder, f"ml-said-{name}-{i:02}", voice.config.sample_rate, sound, words)
    import torch
    from transformers import AutoTokenizer, VitsModel
    model, tokenizer = VitsModel.from_pretrained("facebook/mms-tts-mal"), AutoTokenizer.from_pretrained("facebook/mms-tts-mal")
    for i, words in enumerate(SAID):
        torch.manual_seed(1)
        with torch.no_grad():
            sound = model(**tokenizer(words, return_tensors="pt")).waveform[0].numpy()
        put(folder, f"ml-said-mms-{i:02}", model.config.sampling_rate, sound, words)


def put(folder, name, rate, sound, words):
    save(folder / f"{name}.wav", rate, sound)
    (folder / f"{name}.txt").write_text(words, "utf-8")


def conformer(kind, folder):
    import onnx_asr
    from huggingface_hub import snapshot_download
    place = snapshot_download(MALAYALAM, local_dir=f"conformer-{kind}",
                              allow_patterns=["vocab.txt", "config.json", "model.int8.onnx" if kind == "int8" else "model.onnx*"])
    model = onnx_asr.load_model("nemo-conformer-ctc", place, quantization="int8" if kind == "int8" else None,
                                providers=["CPUExecutionProvider"])
    asr = getattr(model, "asr", model)
    kept = {}
    real = asr._encode

    def encode(*args, **kwargs):
        out = real(*args, **kwargs)
        kept["last"] = np.asarray(out[0])[0]
        return out
    asr._encode = encode
    (folder / f"logits-{kind}").mkdir(exist_ok=True)

    def hear(sound, name):
        text = str(model.recognize(sound, sample_rate=RATE))
        np.savez_compressed(folder / f"logits-{kind}" / f"{name}.npz", logits=kept["last"].astype(np.float16))
        return text
    return hear


def whisper(folder):
    from faster_whisper import WhisperModel
    model = WhisperModel("rontroy/whisper-large-v3-malayalam-ct2", device="cpu", compute_type="int8")
    return lambda sound, name: " ".join(s.text for s in model.transcribe(sound, language="ml", beam_size=1)[0])


def omni(folder):
    import torch
    from transformers import pipeline
    asr = pipeline("automatic-speech-recognition", model="hf-audio/omniasr-ctc-1b-v2", dtype=torch.bfloat16)
    return lambda sound, name: asr(sound.copy())["text"]


def main():
    folder, *wanted = Path(sys.argv[1]), *sys.argv[2:]
    if "--make" in wanted:
        make(folder)
        wanted.remove("--make")
    results = {}
    for name in wanted:
        try:
            hear = conformer(name, folder) if name in ("int8", "fp32") else {"whisper": whisper, "omni": omni}[name](folder)
            for kind in ("said", "read"):
                results[f"{name} {kind}"] = measure(hear, name, sorted(folder.glob(f"ml-{kind}-*.wav")))
        except Exception as error:  # one model that won't load must not lose the others
            print(f"!! {name}: {type(error).__name__}: {error}", flush=True)
    print(json.dumps(results, indent=1))


def measure(hear, model, files):
    words = letters = wrong_words = wrong_letters = took = seconds = 0
    for path in files:
        wanted, sound = clean(path.with_suffix(".txt").read_text("utf-8")), prepare(load(path))
        started = time.monotonic()
        heard = hear(sound, path.stem)
        took += time.monotonic() - started
        seconds += len(sound) / RATE
        got = clean(heard)
        words, letters = words + len(wanted), letters + len("".join(wanted))
        wrong_words += distance(wanted, got)
        wrong_letters += distance("".join(wanted), "".join(got))  # spaces don't count: "വാട്സ് ആപ്പ്" is right
        print(f"{model} {path.stem} | {' '.join(wanted)} | {heard}", flush=True)
    return {"clips": len(files), "words wrong %": round(100 * wrong_words / words),
            "letters wrong %": round(100 * wrong_letters / letters),
            "seconds per second of sound": round(took / seconds, 2)}


if __name__ == "__main__":
    main()
