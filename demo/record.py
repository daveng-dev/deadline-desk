"""Record a real run of the agent and render the terminal output as demo.mp4 and demo.gif.

Trace trees come from the spans of this run, built from their parent ids. The
closing totals are read from evidence-verify/. Lines are held briefly so they can be
read. Spans are captured locally: this is not the Sentry UI.
"""
import json
import os
import subprocess
import sys
import tempfile
import textwrap

from PIL import Image, ImageDraw, ImageFont

here = os.path.dirname(os.path.abspath(__file__))
root_dir = os.path.dirname(here)
sys.path.insert(0, root_dir)
import sentry_sdk
import agent
import run_eval


def tree(spans):
    """One block per trace: each invoke_agent with its child spans under it."""
    out = [f"trace {t[:8]}" for t in dict.fromkeys(s["trace_id"] for s in spans)]
    ids = {s["span_id"] for s in spans}
    roots = [s for s in spans if s["parent_span_id"] not in ids]
    for r in roots:
        kids = [s for s in spans if s["parent_span_id"] == r["span_id"]]
        out.append(line("  ", r))
        for i, k in enumerate(kids):
            out.append(line("    └─ " if i == len(kids) - 1 else "    ├─ ", k))
    return out


def line(prefix, s):
    a = s["attributes"]
    tokens = (f'  in={a["gen_ai.usage.input_tokens"]:<4} out={a["gen_ai.usage.output_tokens"]}'
              if "gen_ai.usage.input_tokens" in a else "")
    name = prefix + s["name"].replace("-Instruct.Q4_1", "")
    return f'{name:<36} {s["ms"]:>6.0f} ms  {s["status"]:<5}{tokens}'


def capture():
    sentry_sdk.flush(5)
    with tempfile.TemporaryDirectory() as tmp:
        run_eval.summarise(run_eval.captured, tmp)
        spans = [json.loads(x) for x in open(f"{tmp}/spans.jsonl")]
    run_eval.captured.clear()
    return spans


from cases_test import TEST

story = TEST[42][0]  # the request the post follows (test case 43)
agent.init_sentry(run_eval.LocalTransport())
agent.llm()
# Each screen is (lines, seconds held after the last line).
screens, runs = [], {}
intro = ["Deadline Desk: a recorded run. Spans captured locally (not the Sentry UI).", "",
         "$ cat request.txt", story, ""]
for version, label, verdict, hold in (
        ("v2b", "1. Green trace, wrong date", "The tool said 09 November. The agent said 2027-10-09.", 4.0),
        ("v2d", "2. Same run with a verify_answer span: it turns red", "", 4.0),
        ("v2c", "3. Fix: code writes the answer from the tool result", "", 4.0),
        ("v2", "How I got here: the first version looped", "", 3.0)):
    out = agent.ask(story, "Australia/Sydney", version)
    spans = capture()
    block = [f"=== {label} ==="] + tree(spans)
    block += [f'convert_time returned: {s["attributes"]["gen_ai.tool.call.result"]}'
              for s in spans if "convert_time" in s["name"]]
    block.append("ANSWER: " + (out["answer"] or "(none: step limit reached)"))
    if verdict:
        block.append(verdict)
    screens.append((intro + block if not screens else block, hold))
    top = next(s for s in spans if s["name"].startswith("invoke_agent"))
    runs[version] = (out["answer"], top["status"], top["attributes"].get("error.type", ""))

r = json.load(open(os.path.join(root_dir, "evidence-verify", "results.json")))
t = json.load(open(os.path.join(root_dir, "evidence-verify", "span_totals.json")))["by_version"]
table = ["=== Frozen 45-case test set (from evidence-verify/) ===",
         "version  right final answer  red: contradiction  model calls  input tokens"]
for v in ("v2", "v2b", "v2d", "v2c", "v5"):
    red = r[v + "/test"]["verify_failed"] if v in ("v2c", "v2d") else "no check"
    table.append(f'{v:<7}  {r[v + "/test"]["answer_correct"]:>15}/45  {red:>18}  {t[v + "/test"]["calls"]:>11}  {t[v + "/test"]["in"]:>12,}')
table.append(f'keyword rules alone, no model: {r["keyword-baseline/test"]["correct"]}/45 dates right')
screens.append((table, 4.0))
pair = ["=== Same request ===", ""]
for v, title in (("v2d", "RED: the model retypes the date"), ("v2c", "GREEN: code writes the sentence")):
    answer, status, why = runs[v]
    pair += [f"{v}  {title}", f"  invoke_agent status: {status} {why}".rstrip(), f"  answer: {answer}", ""]
screens.append((pair, 5.0))

font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 19)
with tempfile.TemporaryDirectory() as tmp:
    playlist, n = [], 0
    for lines, hold in screens:
        wrapped = [w for x in lines
                   for w in (textwrap.wrap(x, 106, subsequent_indent="    ", drop_whitespace=False) or [""])]
        assert len(wrapped) <= 27, "screen too tall"
        for i in range(len(wrapped)):
            img = Image.new("RGB", (1280, 720), (18, 18, 24))
            d = ImageDraw.Draw(img)
            for row, x in enumerate(wrapped[:i + 1]):
                colour = ((255, 120, 110) if " error" in x or x.startswith("v2d  RED") else
                          (110, 220, 130) if x.startswith(("v2c  GREEN", "  invoke_agent status: ok")) else
                          (255, 205, 90) if x.startswith(("===", "The tool said")) else (225, 225, 225))
                d.text((24, 16 + row * 26), x, font=font, fill=colour)
            img.save(f"{tmp}/{n:03}.png")
            playlist.append(f"file '{tmp}/{n:03}.png'\nduration {hold if i == len(wrapped) - 1 else 0.15}\n")
            n += 1
    playlist.append(f"file '{tmp}/{n - 1:03}.png'\n")
    open(f"{tmp}/list.txt", "w").write("".join(playlist))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i",
                    f"{tmp}/list.txt", "-vf", "fps=20,format=yuv420p", f"{here}/demo.mp4"], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{here}/demo.mp4", "-vf",
                    "fps=10,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse",
                    f"{here}/demo.gif"], check=True)
open(f"{here}/transcript.txt", "w").write("\n".join(x for lines, _ in screens for x in lines) + "\n")
