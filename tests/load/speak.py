"""Many people talking to a running server at once (needs a recorded sentence).

    python -m airhail_server --port 8791 --no-llm
    python tests/load/speak.py clip.wav --people 20 --spread 10

clip.wav: 16-bit, someone saying "Open purchase invoices from Apex Traders for last month".
"""

import argparse
import asyncio
import json
import random
import sys
import time
import wave
from pathlib import Path

import numpy as np
import websockets

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
from demo_manifest import MANIFEST  # noqa: E402


def load(path):
    with wave.open(path) as w:
        rate, ch = w.getframerate(), w.getnchannels()
        a = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32).reshape(-1, ch).mean(1)
    a = np.interp(np.arange(0, len(a), rate / 16000), np.arange(len(a)), a)
    loud = np.where(np.abs(a) > 400)[0]
    a = a[loud[0]:loud[-1] + 1]
    return np.concatenate([np.zeros(8000), a]).astype("<i2").tobytes()


async def person(url, pcm, delay):
    await asyncio.sleep(delay)
    async with websockets.connect(url) as ws:
        await ws.send(json.dumps({"type": "hello", "manifest": MANIFEST, "today": "2026-12-26"}))
        await ws.send(json.dumps({"type": "audio_start"}))
        spoke = {}

        async def talk():                      # real time, like a microphone
            t0, chunk = time.perf_counter(), 3200
            data = pcm + bytes(32000 * 30)
            for n, i in enumerate(range(0, len(data), chunk)):
                if i >= len(pcm):
                    spoke.setdefault("end", time.perf_counter())
                await asyncio.sleep(max(0, t0 + n * 0.1 - time.perf_counter()))
                await ws.send(data[i:i + chunk])
        talker = asyncio.create_task(talk())
        heard = None
        try:
            while True:
                m = json.loads(await asyncio.wait_for(ws.recv(), 60))
                if m["type"] == "heard":
                    heard = (time.perf_counter() - spoke["end"], m["text"], m["stt_ms"])
                elif m["type"] == "call":
                    await ws.send(json.dumps({"type": "result", "id": m["id"], "ok": True}))
                elif m["type"] == "done":
                    return "ok", heard, time.perf_counter() - spoke["end"], m["timing"]["server_ms"]
                elif m["type"] in ("error", "no_speech"):
                    return m.get("message", "no speech"), heard, 0, 0
        finally:
            talker.cancel()


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("clip")
    ap.add_argument("--url", default="ws://127.0.0.1:8791/v1/session?key=pk_local_dev")
    ap.add_argument("--people", type=int, default=10)
    ap.add_argument("--spread", type=float, default=0, help="seconds over which they start")
    args = ap.parse_args()
    random.seed(1)
    pcm = load(args.clip)
    out = await asyncio.gather(*(person(args.url, pcm, random.random() * args.spread)
                                 for _ in range(args.people)), return_exceptions=True)
    good = [o for o in out if isinstance(o, tuple) and o[0] == "ok"]
    print(f"{args.people} people over {args.spread:.0f} s: {len(good)} done")
    for o in out:
        if o not in good:
            print("  failed:", o)
    if good:
        t = sorted(o[2] for o in good)
        print(f"  end of speech to done: median {t[len(t) // 2]:.1f} s, slowest {t[-1]:.1f} s "
              f"(includes 1.0 s of silence)")
        print(f"  server time per command: slowest {max(o[3] for o in good):.0f} ms")
        print(f"  transcripts: {sorted({o[1][1] for o in good})}")


asyncio.run(main())
