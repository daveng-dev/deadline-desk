"""Run all versions over the cases with Sentry spans captured locally.

With SENTRY_DSN set and --send, spans go to Sentry instead of a local file.
"""
import argparse
import json
import os
import statistics
import time

import sentry_sdk
from sentry_sdk.transport import Transport

import agent
from agent import states
from cases import DEV
from cases_test import TEST
from tools import convert_time, find_dates, rule_pick

captured = []


class LocalTransport(Transport):
    """Keeps every envelope the real SDK would have sent over the network."""

    def capture_envelope(self, envelope):
        captured.append(envelope.serialize())


def keyword_baseline(text):
    """No model at all: the rule-based competitor the model has to beat."""
    return int(rule_pick(find_dates(text))[1:])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--send", action="store_true", help="send to SENTRY_DSN")
    p.add_argument("--versions", nargs="+", default=["v1", "v2", "v2b", "v2d", "v2c", "v3", "v4", "v5"])
    p.add_argument("--out", default="evidence")
    p.add_argument("--no-new-trace", action="store_true",
                   help="reproduce the one-trace bug")
    a = p.parse_args()
    if a.no_new_trace:
        sentry_sdk.traces.new_trace = lambda: None
    agent.init_sentry(None if a.send else LocalTransport())
    agent.llm()
    os.makedirs(a.out, exist_ok=True)
    report = {}
    for split, cases in (("dev", DEV), ("test", TEST)):
        base = sum(keyword_baseline(t) == want for t, want in cases)
        report[f"keyword-baseline/{split}"] = {"correct": base, "of": len(cases)}
        for n in (1, 2, 3):
            report[f"always-date-{n}/{split}"] = {"correct": sum(w == n for _, w in cases), "of": len(cases)}
        report[f"always-last-date/{split}"] = {
            "correct": sum(w == len(find_dates(t)) for t, w in cases), "of": len(cases)}
        for v in a.versions:
            rows = []
            for n, (text, want) in enumerate(cases, 1):
                start = time.perf_counter()
                out = agent.ask(text, "Australia/Sydney", v, conv=f"{v}-{split}-{n}")
                right = convert_time(find_dates(text)[want - 1]["iso"], "Australia/Sydney")
                converted = out.get("local")
                rows.append({"case": n, "want": f"d{want}", "got": out.get("date_id"),
                             "correct": out.get("date_id") == f"d{want}", "ok": out["ok"],
                             "answer_correct": states(out["answer"], right),
                             "answer_matches_tool": bool(converted) and states(out["answer"], converted),
                             "why": out.get("why"), "answer": out["answer"],
                             "verified": out.get("verified"),
                             "local": out.get("local"), "scores": out.get("scores"),
                             "agree": out.get("agree"),
                             "seconds": round(time.perf_counter() - start, 3)})
            report[f"{v}/{split}"] = {
                "correct": sum(r["correct"] for r in rows), "of": len(rows),
                "answer_correct": sum(r["answer_correct"] for r in rows),
                "finished": sum(r["ok"] for r in rows),
                "finished_not_matching_tool": sum(r["ok"] and not r["answer_matches_tool"] for r in rows),
                "finished_without_conversion": sum(r["ok"] and not r["local"] for r in rows),
                "verify_failed": sum(r["verified"] is False for r in rows),
                "verify_passed": sum(r["verified"] is True for r in rows),
                "median_seconds": statistics.median(r["seconds"] for r in rows), "rows": rows}
    sentry_sdk.flush(10)
    with open(f"{a.out}/results.json", "w") as f:
        json.dump(report, f, indent=1)
    for k, r in report.items():
        print(k, f'{r["correct"]}/{r["of"]}', {x: r[x] for x in r if x not in ("rows", "correct", "of")})
    if not a.send:
        with open(f"{a.out}/envelopes.bin", "wb") as f:
            f.write(b"\n".join(captured))
        summarise(captured, a.out)


def summarise(envelopes, out):
    """Decode the captured envelopes into one JSON line per span."""
    from sentry_sdk.envelope import Envelope
    spans = []
    for raw in envelopes:
        for item in Envelope.deserialize(raw).items:
            if item.headers.get("type") != "span":
                continue
            payload = json.loads(item.payload.get_bytes())
            for s in payload["items"]:
                attrs = {k: v["value"] for k, v in s["attributes"].items()}
                spans.append({**{k: s.get(k) for k in ("trace_id", "span_id", "parent_span_id",
                                                       "name", "status")},
                              "ms": round((s["end_timestamp"] - s["start_timestamp"]) * 1000, 2),
                              "attributes": attrs})
    with open(f"{out}/spans.jsonl", "w") as f:
        f.writelines(json.dumps(s) + "\n" for s in spans)
    totals = {}
    for s in spans:
        at = s["attributes"]
        key = s["trace_id"]
        t = totals.setdefault(key, {"v": None, "calls": 0, "in": 0, "out": 0, "tool_err": 0, "contradiction": 0, "error_spans": 0, "ms": {}})
        op = at.get("gen_ai.operation.name")
        t["ms"][op] = t["ms"].get(op, 0) + s["ms"]
        if op == "chat":
            t["calls"] += 1
            t["in"] += at["gen_ai.usage.input_tokens"]
            t["out"] += at["gen_ai.usage.output_tokens"]
        if op == "execute_tool" and s["status"] == "error":
            t["contradiction" if at.get("error.type") == "answer_contradicts_tool" else "tool_err"] += 1
        if s["status"] == "error":
            t["error_spans"] += 1
    by_version = {}
    for s in spans:
        at = s["attributes"]
        if at.get("gen_ai.operation.name") != "invoke_agent":
            continue
        split = at["gen_ai.conversation.id"].split("-")[1]
        t = totals[s["trace_id"]]
        g = by_version.setdefault(f'{at["app.version"]}/{split}', {"runs": 0, "calls": 0, "in": 0, "out": 0, "tool_err": 0, "contradiction": 0, "error_spans": 0, "agent_ms": 0, "chat_ms": 0})
        g["runs"] += 1
        for k in ("calls", "in", "out", "tool_err", "contradiction", "error_spans"):
            g[k] += t[k]
        g["agent_ms"] += t["ms"].get("invoke_agent", 0)
        g["chat_ms"] += t["ms"].get("chat", 0)
    with open(f"{out}/span_totals.json", "w") as f:
        json.dump({"spans": len(spans), "by_version": by_version}, f, indent=1)
    print("spans:", len(spans))
    for k, v in by_version.items():
        print(k, {x: round(y) for x, y in v.items()})


if __name__ == "__main__":
    main()
