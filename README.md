# SAKSHI

An offline tutor that tries to find out why you got a question wrong.

It runs on a Raspberry Pi 5 with the network off. We won the Namma AI Hackathon 2026 (Arm × IIIT Bangalore × NASSCOM, Problem 1: AI for Inclusive Education) with it, and took home ₹1,50,000.

[Model release](https://github.com/ArushJain-697/namma-ai/releases/tag/guru-0.6b-v1) · [Design decisions](docs/JUDGE_BRIEF.md) · [Learning maths](docs/RETENTION_MATH.md) · [MIT licence](LICENSE)

<img src="docs/images/sakshi-device.jpg" alt="The Sakshi device: a Raspberry Pi 5 in a 3D-printed case with a small screen, three buttons and a USB camera" width="460">

## What it does

A quiz score tells a student she got something wrong, but not why. If she thinks friction only acts on moving objects, she carries that into every later chapter.

You give Sakshi a 150-300 word passage. Then it:

1. Writes a short summary a Class 6-10 student can follow.
2. Asks multiple-choice questions where each wrong option is a mistake students really make. We have a list of 4,080 of them.
3. Works out which wrong idea she probably has. One slip isn't enough to decide.
4. Explains the fix, checks the simpler idea underneath, then moves back up.
5. Asks again on later days until the wrong idea is gone.

The model doesn't get the last word. Code picks the sentence to ask about, rules throw out questions that give the answer away, a second model has to agree on the correct answer, and each answer comes with the sentence that proves it.

## The model

GURU-0.6B (Grounded Understanding, Runs Unplugged) is Qwen3-0.6B fine-tuned with LoRA. It does two jobs: write a question and its answer, then write three believable wrong answers.

It runs on ExecuTorch 1.5.1 with 4-bit weights, on the Arm CPU only. We picked 0.6B so a summary and quiz take about a minute. The 1.7B model writes about 3× slower and wasn't clearly better on our data.

## How it works

```mermaid
flowchart TD
    A[Passage: camera + OCR, or a saved page] --> B[Summary<br/>one own-words sentence per third]
    A --> C[Pick key sentences<br/>code, not the model]
    C --> D[GURU job Q<br/>question + answer]
    D --> E[GURU job W<br/>3 believable wrong answers]
    E --> F{Checks<br/>giveaways · duplicates · self-check}
    F -- fail --> C
    F -- pass --> G[Link each wrong option<br/>embedding shortlist → NLI rerank → abstain]
    G --> H[Adaptive session<br/>Bayes · BKT · prerequisite walk]
    H --> I[(Saved learner)]
    I --> J[FSRS-6 schedule<br/>Revision · Mentor Study · Diagnostics]
```

Questions show up one at a time. While the student answers one, the Pi writes the next, so she only really waits for the first.

When she gets one wrong:

```mermaid
flowchart TD
    Q[Ask about concept C] -->|right| OK[Done: FSRS Good or Easy]
    Q -->|wrong| DX[Bayes: which belief?<br/>ask the most informative question]
    DX --> FIX[Show the belief and its fix]
    FIX --> DOWN[Step down to C's prerequisites]
    DOWN --> SOLID{Prerequisites solid?}
    SOLID -- no --> BLOCK[Stop. Save C as blocked<br/>first in the next revision]
    SOLID -- yes --> UP[Real-life question on C]
    UP --> GATE{Right and P learned ≥ 0.7?}
    GATE -- yes --> HARD[Climb on: FSRS Hard]
    GATE -- no --> RETRY[Re-teach, one more try, then stop]
```

The device has two processes:

```mermaid
flowchart LR
    subgraph UI [UI process: screen app]
        S[ILI9225 screen<br/>landscape 220×176] --- BT[3 GPIO buttons]
        CAM[USB camera 1080p<br/>sharpest of the last 1 s] --> OCR[PP-OCRv6 line model<br/>RapidOCR]
        OCR -. unsure .-> VL[PaddleOCR-VL 0.9B<br/>llama.cpp]
    end
    subgraph EN [Engine process: ExecuTorch]
        G[GURU-0.6B .pte] --- Q3[Qwen3-0.6B .pte<br/>summary + self-check]
        EM[bge-small .pte] --- NLI[NLI cross-encoder .pte]
        R[Bayes · BKT · FSRS · graph]
    end
    UI <-->|JSON lines| EN
    EN --> ST[(learner.json)]
```

### Linking a wrong option to a misconception

We only look at misconceptions from the passage's topics, rank them by embedding similarity, then re-rank with a small NLI model:

$$\text{score}(m) = \cos(e_x, e_m) + 0.3\,P_{\text{entail}}(x \Rightarrow m), \qquad \text{link}(x) = \begin{cases} \arg\max_m \text{score}(m) & \cos \ge 0.76 \\ \text{none} & \text{otherwise} \end{cases}$$

If nothing is close enough, we leave it unlinked. A weak match shouldn't diagnose anyone.

### Deciding what she believes

For each concept, the options are its misconceptions, "knows it" and "guessing":

$$P(h \mid o) = \frac{P(o \mid h)\,P(h)}{\sum_{h'} P(o \mid h')\,P(h')}, \qquad \text{EIG}(q) = H(P) - \sum_o P(o)\,H\big(P(\cdot \mid o)\big)$$

We only name a belief at 80% probability, and only if she picked it at least twice, more than any other. In simulation, a random guesser got a belief wrongly named on 3.8% of diagnosed concepts (it used to be 45.8%). This needs 5 or more questions per concept to work well.

### Tracking learning and forgetting

We use Bayesian Knowledge Tracing (slip 0.10, guess 0.25 for recall or 0.15 for real-life questions, learning rate 0.2):

$$P(L \mid \checkmark) = \frac{P(L)(1-s)}{P(L)(1-s) + (1-P(L))\,g}, \qquad P(L \mid \times) = \frac{P(L)\,s}{P(L)\,s + (1-P(L))(1-g)}, \qquad P(L) \leftarrow P(L) + (1-P(L))\,T$$

For forgetting we use FSRS-6 with its default settings, which aren't fitted to children yet:

$$R(t, S) = \left(1 + F\,\frac{t}{S}\right)^{-w_{20}}, \qquad F = 0.9^{-1/w_{20}} - 1$$

Revision starts with whatever is most at risk:

$$P(L)_{\text{today}} = P(L)_{\text{saved}} \cdot R(t, S), \qquad \text{priority}(C) = 1 - P(L)_C \cdot R_C(t)$$

## Numbers

All of these come from scripts in this repo.

On a Raspberry Pi 5 (8 GB), no network:

| Measurement | Value |
|---|---|
| Prefill / decode | 122 / 12.1 tokens/s |
| Summary + 3 questions, start to finish | about 70 s (an older pipeline did 57.9 s in one run; the current one needs a repeat measurement) |
| Writing each question (hidden while she answers the last one) | 15.7 s |
| Summary | 9.2 s |
| Peak memory: GURU / + summary model / everything | 1.48 / 2.7 / 3.2 GB |
| Model file (4-bit) | 469 MB |

Threads (171-token prompt, 128 new tokens, median of 3):

| Threads | Prefill tokens/s | Decode tokens/s |
|---|---|---|
| 1 | 50.9 | 15.7 |
| 2 | 92.3 | 17.8 |
| 4 | 140.6 | 16.1 |

Decode is fastest at 2 threads, but a whole quiz run (16 model calls) is fastest at 4: 41.8 s, against 43.3 s on 3 and 49.9 s on 2. Switching thread count in the middle of a generation crashed ExecuTorch, so we don't. Scripts: `scripts/pi_thread_bench.py`, `scripts/pi_thread_split.py`.

Things we fixed:

| Change | Before | After |
|---|---|---|
| Stop when the answer is complete (the model never wrote its end token) | 147 s | 86 s, same output |
| `max_seq_len` 2,048 → 1,024 | 2.49 GB | 1.67 GB, same answers 8/8 |
| Removed a second wrong-answer run (identical in 38/38 calls) | 6.7 s/question | 4.6 s/question (Mac) |
| Summarise one sentence per third | 86 words, 44% copied | 44 words, 26% copied |

Question quality, blind-graded on 40 frozen passages:

| Version | Result |
|---|---|
| Plain Qwen3-0.6B, best of 4 prompts | 19% sensible, answer key right 73% |
| LoRA on SciQ + RACE (4,300 questions) | 30% sensible, answer key right 82% |
| Two-job GURU vs single call | 8/12 vs 3/12 good in a blind read |

Quantization (held-out loss, question job / wrong-answer job):

| Precision | Loss |
|---|---|
| bf16 | 1.217 / 1.429 |
| 8-bit (720 MB) | 1.223 / 1.436 |
| 4-bit (469 MB, what we ship) | 1.345 / 1.564 |

Linking, on 3,647 wrong-option and misconception pairs we labelled:

| Metric | Value |
|---|---|
| Right belief first / in top 5, held-out half | 52% / 83% (59% / 91% when the topic is known) |
| Right topic for test passages | 39 / 40 |
| Off-syllabus passages caught | 12 / 12, no false alarms |

We also tried small fact-checking models on 10 questions with answer keys we knew were wrong. They caught at most 3, so we left that out. One of our pitch claims, "our quiz beats word-spotting", turned out false for a prompt-only version, so we dropped it. The rest of these calls are in [`docs/JUDGE_BRIEF.md`](docs/JUDGE_BRIEF.md).

## Install

```bash
git clone https://github.com/ArushJain-697/namma-ai.git && cd namma-ai
python -m venv .venv && .venv/bin/pip install executorch==1.5.1 torch numpy tokenizers fsrs pytest
bash scripts/get_models.sh          # GURU, the summary model, the helper models and the index (checksum-verified)
```

The script picks the fast or portable build for your CPU. Add `--8bit`, `--adapters` or `--all` for more. On a Raspberry Pi, use the offline installer `pi/install.sh` with `pi/CHECKLIST.md` (packages are in `pi/requirements-pi.txt`).

```bash
python scripts/sakshi_app.py study passage.txt     # summary, questions, adaptive session
python scripts/sakshi_app.py review                # a later day: re-check old mistakes
```

To load passages onto the device:

```bash
pi/send_passages.sh --paste judge1        # the clipboard becomes ~/passages/judge1.txt on the Pi
~/start_sakshi.sh                         # on the Pi: screen + buttons
```

## Tests

```bash
python -m pytest -q --ignore=tests/test_resident.py     # 214 tests
python -m pytest -q tests/test_retention.py             # Bayes, BKT, prerequisite walk, FSRS
python -m pytest -q tests/test_review.py                # climb gate, blocked concepts, review days
```

`test_resident.py` needs Linux namespaces and runs on the Pi.

## Folders

```
pi/                 offline installer, tests, screen UI, passage upload
scripts/            engine, app, quiz pipeline, dataset builders, evaluation
src/sakshi/         ExecuTorch backends, misconception linking, retention (Bayes, BKT, FSRS)
train/              LoRA fine-tuning and export
data/               misconception graph, training data, frozen test passages
results/            evaluation outputs
docs/               design decisions, maths, submission, pitch, history
research_notes/     research behind the choices
tests/              pytest
```

## What's still weak

- All diagnosis numbers come from simulated students. We haven't tested with real ones, and the probabilities are set by hand.
- We haven't measured question quality for the 4-bit pipeline we ship. The test passages were also used during development.
- Held-out losses are optimistic: the validation set overlapped version 1's (200 of 310 rows) and we picked checkpoints on it. Seed noise is about 0.02-0.04, so most model comparisons are ties.
- The demo bank has only 3 questions per concept, too few to name a belief in one session.
- We don't have an off-syllabus test set big enough to give a catch rate. There were no false alarms on 401 syllabus passages.
- The end-token fix is only tested against a fake runner, not on the Pi.
- Some RACE passage text is in `data/`. See `THIRD_PARTY_NOTICES.md` and `MODEL_CARD.md`.

## Credits

The idea that each wrong option should reveal a misconception comes from Eedi's diagnostic questions. "Code decides, model explains" comes from Toddle AI, and summary prompts that keep numbers and names come from LENTERA. We used the ideas, not their code.

## Licence

The code is [MIT](LICENSE). The model weights were trained on SciQ (CC BY-NC 3.0) and RACE (research only), so they're for research and education, not commercial use.

## Team

<img src="docs/images/team.jpg" alt="The Sakshi team at IIIT Bangalore after winning the Namma AI Hackathon 2026" width="720">

Trishanu Mazumdar, Vishnu Suhas Chinta and me, Arush Jain (Team Nucleus). We were felicitated at Bengaluru Tech Summit 2026.
