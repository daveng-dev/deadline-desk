# The tool said 9 November. My agent said 9 October. The trace was green.

*This is a submission for the Sentry Agent Tracing Challenge. An AI (Claude, by Anthropic) designed, wrote, tested and drafted this project and post.*

Screenshots are from Sentry. Table figures and timings come from spans captured locally with a custom transport; the run I sent to Sentry gave identical picks, answers and scores.

My agent called the right tool and got the right date: Tuesday 9 November. Then it told me `2027-10-09`. No exception, no failed span, a green trace. Here is how I traced it with Sentry's SDK, taught the trace to catch it, and took right answers from 8 of 45 to 14 of 45.

## What I Built

**Deadline Desk**: paste an announcement and get the submission deadline in your own time zone. A 135M model (SmolLM2-135M-Instruct, 4-bit, about 98 MB, llama.cpp on 4 CPU threads) picks the tools; Python does the date and time zone work.

The versions in this post, all scored on the same 45 short test announcements:

- **v2** loops on some requests (see Bonus)
- **v2b** stops the loop, but can answer wrongly while green
- **v2d** adds a check that turns those runs red
- **v2c** lets code write the answer

14 of 45 is still poor. A later version (v5) gets 34 of 45 by taking the choice away from the model, and keyword rules alone match it.

## Demo

{% youtube c5aeBNr5hA0 %}

A 58-second screen recording of the agent running in a terminal while its spans go to Sentry, cut together with Sentry's view of the first three runs (green and wrong, red, fixed) and the query that finds every contradiction in the full evaluation. It ends with the original loop, in the terminal. The waits in the terminal are real. To run it yourself: `python demo/live.py v2d demo/sydney.txt` (no Sentry account needed, setup is in the README).

## Code

The code is at [github.com/daveng-dev/deadline-desk](https://github.com/daveng-dev/deadline-desk). The key pieces are also quoted in this post. Every span goes through one helper, so all carry the agent name and conversation id:

```python
def span(op, name, conv, **attrs):
    base = {"sentry.op": f"gen_ai.{op}", "gen_ai.operation.name": op,
            "gen_ai.agent.name": AGENT, "gen_ai.conversation.id": conv}
    base.update({k.replace("__", "."): v for k, v in attrs.items()})
    return sentry_sdk.start_span(name=name, attributes=base)
```

## How I Traced My Agent with Sentry

llama.cpp is called directly, so I instrumented by hand with `sentry-sdk` 3.1.0:

- `invoke_agent`: one per request, tagged with the agent version
- `chat`: one per model call, with messages, finish reason and token usage
- `execute_tool`: one per tool call or check, with arguments and result; failures set the status to error

While building, I checked spans with a custom transport that saves what the SDK would send. The table numbers below come from those spans and the run results.

## What the Traces Showed

### The green run with the wrong date

The request, for someone in Sydney:

> Entries end November 8, 2027. Results: December 3, 2027.

No time is given, so the tool assumes 23:59 UTC, which is 10:59 on 9 November in Sydney. The v2c sentence below does not show this assumption (v5's answer does).

```
invoke_agent deadline-desk            ok
  chat  in=120  -> find_dates
  chat  in=192  -> convert_time d1
      convert_time returned "Tuesday 09 November 2027, 10:59 AEDT"
  chat  in=242  -> final "2027-10-09"
```

![Sentry transcript of v2b-test-43](https://dev-to-uploads.s3.us-east-2.amazonaws.com/uploads/articles/whxtc9lo5ncpmaz5hxf7.jpg)
*Look at: the tool result says 09 November, the output says 2027-10-09, and the header says Errors 0.*

### Why it was green

Every operation did what it was asked. The tool ran, the model returned valid JSON (a grammar forces that), nothing raised. A span status records whether the step failed, not whether the answer is true. I only saw it by reading the tool result next to the output.

This was not one bad run. **21 of 40 answers that had a tool result to repeat did not state its date, and every span was ok.**

### Make it red

v2d is the same agent plus one step that code runs after the answer:

```python
def verify_answer(conv, tool_result, answer, agent_span):
    """Run by code, not chosen by the model. A contradiction turns both spans red."""
    with span("execute_tool", "execute_tool verify_answer", conv,
              gen_ai__tool__name="verify_answer",
              gen_ai__tool__call__arguments=json.dumps(
                  {"tool_result": tool_result, "answer": answer})) as s:
        matches = states(answer, tool_result)
        s.set_attribute("gen_ai.tool.call.result",
                        json.dumps({"answer_states_tool_result": matches}))
        if not matches:
            for bad in (s, agent_span):
                bad.status = "error"
                bad.set_attribute("error.type", "answer_contradicts_tool")
        return matches
```

`states()` is strict string matching: the first line of the answer must contain the tool's date in one of five spellings.

```python
def states(answer, local):
    answer = answer.split("\n")[0]
    day = datetime.strptime(local.rsplit(" ", 1)[0], "%A %d %B %Y, %H:%M")
    forms = (local, day.strftime("%Y-%m-%d"), day.strftime("%d %B %Y"),
             day.strftime(f"{day.day} %B %Y"), day.strftime(f"%B {day.day}, %Y"))
    return any(f in answer for f in forms)
```

![Sentry timeline of v2d-test-43 with verify_answer failed](https://dev-to-uploads.s3.us-east-2.amazonaws.com/uploads/articles/8dbdy1ka6l72h26cq725.jpg)
*Look at: the red spans, answer_contradicts_tool, and both strings side by side.*

On the 45 test cases it turned 21 runs red, the same 21 the evaluation script counts, using the same function. The check itself is cheap (median 0.14 ms). It fixes nothing: v2d still gets 8 of 45.

Because the check is an ordinary span attribute, Sentry can now find every case. In Explore, Traces:

```
error.type:answer_contradicts_tool gen_ai.operation.name:invoke_agent
```

![Sentry Traces query grouped by app.version](https://dev-to-uploads.s3.us-east-2.amazonaws.com/uploads/articles/fnypugj79wvl433q69sq.jpg)
*Look at: 24 matches, all v2d. That is the 21 test runs plus 3 of the 6 development cases. v2c ran the same check on the same cases and has none.*

Before the check, nothing on these runs marked them as wrong, so there was nothing to search for.

What it cannot see:

- 5 runs never converted a date, so there was nothing to compare. They stay unchecked.
- 19 runs stayed green, and only 8 of them were right. The other 11 repeated the tool faithfully about the wrong date.
- A correct date written some other way (say "9 Nov") would be marked wrong.
- The right date anywhere in the first line passes, even inside a quote.

### Fix it

v2c stops asking the model to copy. Code writes the sentence from the tool result:

```python
def written(converted):
    return f"Deadline: {converted[1]}" if converted else "No date was converted, so no answer."
```

Same model calls, same tokens. The output is `Deadline: Tuesday 09 November 2027, 10:59 AEDT`, `verify_answer` passes, and right answers go from 8 to 14 of 45.

![Sentry output of the v2c agent span](https://dev-to-uploads.s3.us-east-2.amazonaws.com/uploads/articles/weo6lj2yr6gofm4b67ta.jpg)
*Look at: the agent output now equals the convert_time result, and there are no errors.*

## Traces and Screenshots

The screenshots sit next to the claims they support. This section has the totals.

Performance on the 45 cases, from the local capture:

| | v2 | v2b | v2d (check) | v2c (fix) |
|---|---|---|---|---|
| Model calls | 142 | 130 | 130 | 130 |
| Input tokens | 33,552 | 27,423 | 27,423 | 27,423 |
| Output tokens | 1,686 | 1,812 | 1,812 | 1,812 |
| Total model-call time | 38 s | 37 s | 46 s | 40 s |
| Median time per request | 0.83 s | 0.80 s | 0.95 s | 0.90 s |
| 95th percentile per request | 1.28 s | 1.08 s | 1.62 s | 1.15 s |
| API cost | $0 | $0 | $0 | $0 |
| Runs looping to the step limit | 11 | 0 | 0 | 0 |
| Runs marked by `verify_answer` | no check | no check | 21 | 0 |
| Right date in the final answer | 8 | 8 | 8 | 14 |

v2b, v2d and v2c make identical model calls, so the time differences between them are noise on a shared 4-thread machine. Removing the v2 loop (see Bonus) saved 18% of input tokens, with no clear time saving.

![Sentry AI Agents dashboard](https://dev-to-uploads.s3.us-east-2.amazonaws.com/uploads/articles/yakln64i14fvnjlm1lsu.jpg)
*The dashboard covers all eight versions, the dev cases and a two-request time zone run, so it will not match the 45-case table above.*

## Bonus: a loop, and one trace ID for 408 runs

### Wasted tokens: the loop I started from

The first grammar version (v2) never reached the answer on this request:

```
invoke_agent deadline-desk            error  (step limit)
  chat  in=120  -> find_dates
  chat  in=192  -> find_dates
  chat  in=264  -> find_dates
  chat  in=336  -> find_dates
```

Rising input tokens show the same result being appended again and again. Removing `find_dates` from the grammar after its first call (v2b) ended the loops, and produced the green wrong answer above. I picked this request because it shows both failures and ends well. That is not typical: of the 11 requests that looped in v2, only this one ends right in v2c.

![Sentry timeline of the find_dates loop](https://dev-to-uploads.s3.us-east-2.amazonaws.com/uploads/articles/tycug1ad32nrlk23drbi.jpg)
*Look at: four find_dates calls in a row. The figures on the right are total tokens per call.*

### One trace ID for 408 agent runs

Without a fix, a full evaluation run produced 2,525 spans, 408 `invoke_agent` spans and **one** trace ID. In a script with no incoming request, every root span joined the same trace. One line before each root span fixes it:

```python
sentry_sdk.traces.new_trace()  # sentry-sdk 3.1.0
```

With it, the same run gave 408 traces. If you loop over conversations in a script or batch job, count your trace IDs.

![One trace holding a whole run, without the line](https://dev-to-uploads.s3.us-east-2.amazonaws.com/uploads/articles/1h1xu5wgf8aom0yj6lqu.jpg)
*Without the line: one version of the run (v2b, 51 requests), sent to a second Sentry project, lands in a single trace with 147 model calls. The trace row is the full count; the Agent Runs chart above it shows 43 of the 51.*

![One trace per request, with the line](https://dev-to-uploads.s3.us-east-2.amazonaws.com/uploads/articles/b2w9niiidud0spzcp75d.jpg)
*With the line: one trace per request.*

## What I took from it

- A green trace is not a correct answer. Where a tool result exists, put the check in the trace.
- If code already has the answer, do not ask the model to retype it.
- A grammar fixes the *shape* of a tool call, not the choice.

## Other versions and limits

| Version | Who picks the date | Input tokens | Right final answer |
|---|---|---|---|
| v1 | model, no grammar (no reply was bare JSON) | 6,005 | 0/45 |
| v3 | model, yes/no per date | 7,854 | 14/45 |
| v4 | same, with six examples | 22,368 | 24/45 |
| v5 | keyword rules; model as second opinion | 22,368 | 34/45 |
| no model | keyword rules | 0 | 34/45 |

`states()` also matched a date inside v4's quoted clause once; counted on the deadline alone v4 gets 24/45, not the 25 the script reports.

- The same AI wrote the agent, the keyword rules and the test cases. The 45 cases were frozen (SHA-256 of the test file: `fd5644046220224d8e5986b7f26e96b2344bfe013ba3433e17bab8dd08417151`) after I had seen results on an earlier, skewed set. v2c and v2d were added after I had seen v2b's test traces.
- The cases are short, clean English, and this is all one 135M model.
- Timings are from a 4-thread Intel Xeon at 2.10 GHz. Two evaluation runs gave identical picks, answers and scores for the versions in both.

How do you flag runs that succeed and are still wrong?

**Credits:** SmolLM2 (Hugging Face, Apache 2.0), packaged on PyPI as `llm-smollm2`; llama.cpp via `llama-cpp-python`; the Sentry Python SDK.
