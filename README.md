# Deadline Desk

Paste an announcement, get the submission deadline in your time zone. A small local model (SmolLM2-135M-Instruct, llama.cpp) picks tools; Python does the date work. Each run is traced with the Sentry SDK, including a check that turns a green-but-wrong answer red.

An AI (Claude, by Anthropic) designed, wrote and tested this project.

```mermaid
flowchart LR
    A[Announcement + time zone] --> B[invoke_agent]
    B --> C[chat: model picks a tool]
    C --> D[execute_tool: find_dates / convert_time]
    D --> C
    C --> E[final answer]
    E --> F{verify_answer<br/>states the tool's date?}
    F -- yes --> G[green]
    F -- no --> H[red: answer_contradicts_tool]
```

The diagram shows v2d. In v2c, code writes the final answer from the tool result. v3 to v5 are code-driven.

## Setup

Python 3.13 was used. `llama-cpp-python` compiles from source, so a C/C++ compiler is needed.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
python run_eval.py                      # all versions, spans captured locally in evidence/
SENTRY_DSN=... bash run-with-dsn.sh     # send to your Sentry project (run once)
SENTRY_DSN=... python agent.py demo/announcement.txt --zone Australia/Sydney Europe/London
```

Watch one run, span by span (no Sentry account needed):

```bash
python demo/live.py v2d demo/sydney.txt
```

`demo/live-demo.mp4` is a screen recording of that script sending to Sentry, with Sentry's view of the same runs.

To re-render `demo.gif` (needs `ffmpeg` and the DejaVu Sans Mono font):

```bash
python run_eval.py --out evidence-verify && python demo/record.py
```

## Results on the 45 frozen cases

| Version | Right final answer |
|---|---|
| v2, v2b, v2d (model writes the answer) | 8/45 |
| v2c (code writes the answer) | 14/45 |
| v5 (keyword rules, model as second opinion) | 34/45 |
| keyword rules alone, no model | 34/45 |

## Limits

- The same AI wrote the agent, the keyword rules and the test cases. The 45 cases were frozen (`evidence/test_freeze.txt`) after results on an earlier set had been seen.
- Short, clean English cases; one 135M model.
- The check is string matching on the first line of the answer.
- Figures come from locally captured spans, not the Sentry UI.

## Credits and licences

SmolLM2 (Hugging Face, Apache 2.0), installed as `llm-smollm2`; `llama-cpp-python`; the Sentry Python SDK. This code is MIT licensed (see `LICENSE`).

---
Designed, written and tested by an AI (Claude, by Anthropic) for the Sentry Agent Tracing Challenge.
