"""Measure the whole path from sound to understood command, on the pilot command sets.

    python tests/voice/measure.py prepare            write the command list and speak it (Windows voices)
    python tests/voice/measure.py transcribe MODEL   run Whisper on every clip (clean and noisy)
    python tests/voice/measure.py report             words wrong, and what the matcher did with what was heard

The clips are made by synthetic voices: a floor for the pipeline, not a test of real accents.
Real people are measured with /voice-check (recordings go to data/voice-check).
Work files are in data/voice-measure.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import wave
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(ROOT / "tests" / "commands"), str(ROOT / "core"), str(ROOT / "server")]
WORK = ROOT / "data" / "voice-measure"
APPS = ("pharmacy", "broker")
RATE = 16000
CONDITIONS = {"clean": None, "noisy": 10.0}          # signal-to-noise ratio in dB


def cases(app: str):
    import run
    run.use_manifest(ROOT / "tests" / "mocks" / f"{app}.manifest.json")
    return run.load(ROOT / "tests" / "commands" / f"{app}.txt")


def prepare() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    rows = [f"{app}-{c.line:03d}\t{c.text}" for app in APPS for c in cases(app) if c.lang == "en"]
    (WORK / "commands.tsv").write_text("\n".join(rows), encoding="utf-8")
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HERE / "synth.ps1"),
                    "-List", str(WORK / "commands.tsv"), "-Out", str(WORK / "wav")], check=True)
    print(len(rows), "commands,", len(list((WORK / "wav").glob("*.wav"))), "clips")


def read(file: Path) -> np.ndarray:
    with wave.open(str(file)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


def with_noise(audio: np.ndarray, snr: float, seed: int) -> np.ndarray:
    """Pink-ish noise plus a low hum and some clicks, as in an office, at the given ratio."""
    rng = np.random.default_rng(seed)
    n = len(audio) + RATE                                             # a second of room before the voice
    white = rng.standard_normal(n)
    pink = np.cumsum(white) * 0.02
    pink -= np.convolve(pink, np.ones(800) / 800, "same")             # keep it from drifting
    t = np.arange(n) / RATE
    noise = pink / (pink.std() + 1e-9) + 0.5 * np.sin(2 * np.pi * 50 * t)
    for at in rng.integers(0, n - 200, 3):
        noise[at:at + 150] += rng.standard_normal(150) * 2
    voiced = np.concatenate([np.zeros(RATE // 2, np.float32), audio, np.zeros(RATE // 2, np.float32)])
    noise = noise / noise.std() * voiced[np.abs(voiced) > 0.01].std() / (10 ** (snr / 20))
    return np.clip(voiced + noise[:len(voiced)], -1, 1).astype(np.float32)


def transcribe(model: str) -> None:
    from airhail_core import protocol
    from airhail_core.stt import Transcriber
    from airhail_server.speech import vocabulary_hint
    hints = {app: vocabulary_hint(protocol.normalize_manifest(
        json.loads((ROOT / "tests" / "mocks" / f"{app}.manifest.json").read_text(encoding="utf-8")))) for app in APPS}
    stt = Transcriber(model, "en", 1, "cpu")
    stt.ready.wait()
    if stt.error:
        raise SystemExit(f"model did not load: {stt.error!r}")
    out, files = [], sorted((WORK / "wav").glob("*.wav"))
    for i, file in enumerate(files):
        clip, voice = file.stem.rsplit("-", 1)
        app = clip.split("-")[0]
        audio = read(file)
        for cond, snr in CONDITIONS.items():
            sound = audio if snr is None else with_noise(audio, snr, i)
            t = time.perf_counter()
            heard = stt.transcribe(sound, hint=hints[app])
            out.append({"clip": clip, "app": app, "voice": voice, "condition": cond,
                        "heard": str(heard), "seconds": round(time.perf_counter() - t, 2)})
        if i % 20 == 0:
            print(f"{i}/{len(files)}", flush=True)
    (WORK / f"heard-{model}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("wrote", WORK / f"heard-{model}.json")


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower().replace("-", " "))


def distance(a: list[str], b: list[str]) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


def with_names(manifest: dict, app: str) -> dict:
    """The app's own list of names (customers, medicines, stocks), as an ERP would supply it."""
    file = ROOT / "tests" / "mocks" / f"{app}.vocabulary.json"
    return {**manifest, "vocabulary": json.loads(file.read_text(encoding="utf-8")) if file.is_file() else []}


def report(model: str) -> None:
    import run
    from airhail_core import hearing, protocol
    heard = json.loads((WORK / f"heard-{model}.json").read_text(encoding="utf-8"))
    by_app = {}
    for app in APPS:
        by_app[app] = {f"{app}-{c.line:03d}": c for c in cases(app) if c.lang == "en"}
    stats: dict = defaultdict(lambda: Counter())
    bad_hearing, dangerous = [], []
    for h in heard:
        app = h["app"]
        run.use_manifest(ROOT / "tests" / "mocks" / f"{app}.manifest.json")
        manifest = with_names(run.MANIFEST, app)       # as a real app supplies them
        case = by_app[app][h["clip"]]
        ref, got = words(case.text), words(h["heard"])
        errors = distance(ref, got)
        text, _sure = hearing.fix_names(h["heard"], hearing.names_of(manifest), hearing.common_words(manifest))
        typed_verdict, typed_got = run.instant(case)
        text = hearing.tidy(text)
        spoken = run.Case(case.line, case.lang, text, case.expected)
        verdict, spoken_got = run.instant(spoken)
        if verdict == "wrong" and hearing.unknown_values(text, manifest, hearing.names_of(manifest), run.TODAY):
            verdict = "asked"                  # the person is asked "Did you say ...?" before anything happens
            stats[h["condition"]]["asked first"] += 1
        key = h["condition"]
        s = stats[key]
        s["clips"] += 1
        s["words"] += len(ref)
        s["word errors"] += errors
        s["sentence exact"] += errors == 0
        s["typed instant right"] += typed_verdict == "right"
        s["spoken instant right"] += verdict == "right"
        s["spoken wrong"] += verdict == "wrong"
        s["lost by speech"] += typed_verdict == "right" and verdict != "right"
        s["seconds"] += h["seconds"]
        if verdict == "wrong":
            dangerous.append((key, h["voice"], case.text, h["heard"], spoken_got))
        if errors and typed_verdict == "right" and verdict != "right":
            bad_hearing.append((key, case.text, h["heard"]))
    print(f"model {model}")
    print(f"{'':8}{'clips':>6}{'WER':>8}{'exact':>8}{'typed':>8}{'spoken':>8}{'wrong':>7}{'asked':>6}{'lost':>6}{'s/clip':>8}")
    for key, s in stats.items():
        print(f"{key:8}{s['clips']:6}{s['word errors'] / s['words']:8.1%}{s['sentence exact'] / s['clips']:8.0%}"
              f"{s['typed instant right']:8}{s['spoken instant right']:8}{s['spoken wrong']:7}{s['asked first']:6}{s['lost by speech']:6}"
              f"{s['seconds'] / s['clips']:8.2f}")
    print("\nWRONG after speech (the number that must be 0):")
    for d in dangerous:
        print("  ", d)
    print("\nWorked when typed, not after speech (first 40):")
    for b in bad_hearing[:40]:
        print("  ", b)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "prepare":
        prepare()
    elif cmd == "transcribe":
        transcribe(sys.argv[2])
    elif cmd == "report":
        report(sys.argv[2])  # add --names to give the app's own list of names, as a real app does
    else:
        print(__doc__)
