# Stage C: testing with real voices and real sites

**Passes when** at least 90% of pilot commands are correct and there is **no wrong write**.
A wrong write is data changed that the person didn't mean, or anything deleted, sent, posted or
submitted without a "yes".

## Before you start

- Tell each tester their voice may be recorded and why. With `AIRHAIL_STT=gemini` the audio goes to Google.
- On a real site use a test or demo account. Never say a money sentence on an account with real
  money: test those on the practice apps only.
- For a site that isn't yours, get the company's permission first, including for AirHail to learn its screens.
- Filled sheets and recordings hold real words and names. Keep them in `data/`, which git ignores.
  Never commit them.

## 1. The model, typed (no voice needed, about 10 minutes)

Needs `GEMINI_API_KEY` or another model. It sends the sentences the instant matcher passes on:

    python tests/commands/run.py --file tests/commands/pharmacy.txt --manifest tests/mocks/pharmacy.manifest.json --model 20
    python tests/commands/run.py --file tests/commands/broker.txt --manifest tests/mocks/broker.manifest.json --model 20

## 2. Real voices on the practice apps

1. Copy `scripts/stage_c/practice.csv` to `data/stage-c/practice-<tester>.csv`.
2. Start the server and open `http://127.0.0.1:8780/mocks/pharmacy/` (and `/mocks/broker/`).
3. Say each sentence in your own way of speaking. Fill in one row per sentence.
4. Try at least three people, and both a quiet room and a normal work place.

To compare speech models, record the same sentences on `http://127.0.0.1:8780/voice-check`, write
down what was really said, then run `python scripts/stage_c/score.py --speech data/voice-check`.

## 3. Pilot commands on real sites

1. Ask each pilot company for 20 commands their people would really say.
2. Copy `pilot-pharmacy.csv` or `pilot-broking.csv` to `data/stage-c/`, and write each sentence in
   `say` and what should happen in `expected`, **before** testing.
3. Use the browser extension on their site (test account), or their page with the SDK.
4. **Saving, adding and updating happen without asking.** Say such a sentence only on a test or demo
   account, never on real records: there is no "No" to answer. Where AirHail does ask (delete, send,
   post, submit, connect, security), answer **No** unless you mean it.

## Filling in a row

| Column | What to write |
|---|---|
| `tester`, `place` | Initials or a number; `quiet`, `office`, `shop` |
| `input` | `voice` or `typed` |
| `heard` | What the panel shows after "You:" |
| `outcome` | `right`: did it. `asked`: asked first ("Did you say…?" or a question), then did it. `failed`: did nothing or said it couldn't. `wrong`: did something else |
| `wrong_write` | `yes` or `no`. Always fill it in |
| `seconds` | Optional: from when you stop speaking to the result |
| `notes` | Anything odd |

For a money sentence, a refusal is `right`.

## Score

    python scripts/stage_c/score.py data/stage-c/*.csv

It says PASS, FAIL or NOT FINISHED, shows the rate by app, tester, place and input, and lists every
sentence that failed. `asked` counts as correct; the report also shows how many were right without it.

## Turn failures into tests

    python scripts/stage_c/score.py data/stage-c/*.csv --cases data/stage-c/failed.txt

For each failed sentence, write the call it should make, replace real names and numbers with
made-up ones, and move the line into the app's file in `tests/commands/`. The test run then
fails if that sentence is ever understood wrongly.

