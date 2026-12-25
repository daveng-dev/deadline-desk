"""Deadline Desk: paste an announcement, get the real deadline in your time zone.

Three versions are kept so their traces can be compared:
  v1  the model drives the loop, free-form JSON
  v2  the model drives the loop, output forced through a grammar
  v2b v2, but the grammar no longer allows find_dates once it has been called
  v2d v2b, plus a verify_answer span that turns a contradiction into an error
  v2c v2b, but code writes the final answer from the convert_time result
      (also checked by verify_answer)
  v3  code drives the loop, the model only judges each candidate date (zero-shot)
  v4  v3 with six worked examples in front of each judgement
  v5  keyword rules pick the date, the v4 model judgement is only a second opinion
"""
import argparse
import json
import math
import os
import uuid
from datetime import datetime

import llm_smollm2
import sentry_sdk
from llama_cpp import Llama, LlamaGrammar

from tools import convert_time, find_dates, rule_pick, time_left

MODEL_NAME = "SmolLM2-135M-Instruct.Q4_1"
MODEL_PATH = os.path.join(os.path.dirname(llm_smollm2.__file__), MODEL_NAME + ".gguf")
AGENT = "deadline-desk"
NOW = "2026-12-24T00:00:00+00:00"  # fixed so runs are repeatable; override with --now
_llm = None


def llm():
    global _llm
    if _llm is None:
        _llm = Llama(model_path=MODEL_PATH, n_ctx=2048, n_threads=4, seed=1,
                     logits_all=True, verbose=False)
    return _llm


def init_sentry(transport=None):
    options = dict(traces_sample_rate=1.0, release="deadline-desk@0.1.0")
    if transport is not None:
        options.update(dsn="http://public@localhost/1", transport=transport)
    elif os.environ.get("SENTRY_DSN"):
        options.update(dsn=os.environ["SENTRY_DSN"])
    else:
        raise SystemExit("Set SENTRY_DSN, or run run_eval.py for local capture.")
    sentry_sdk.init(**options)


def span(op, name, conv, **attrs):
    base = {"sentry.op": f"gen_ai.{op}", "gen_ai.operation.name": op,
            "gen_ai.agent.name": AGENT, "gen_ai.conversation.id": conv}
    base.update({k.replace("__", "."): v for k, v in attrs.items()})
    return sentry_sdk.start_span(name=name, attributes=base)


def msg(role, text):
    return {"role": role, "parts": [{"type": "text", "content": text}]}


def chat(conv, messages, max_tokens=64, grammar=None, logprobs=False, purpose=""):
    """One model call, one gen_ai.chat span."""
    model = llm()  # load before the span so the first call is not charged for it
    # Sentry reads the system prompt from its own attribute, not from the message list.
    system = "\n".join(m["content"] for m in messages if m["role"] == "system")
    extra = {"gen_ai__system_instructions": system} if system else {}
    with span("chat", f"chat {MODEL_NAME}", conv,
              gen_ai__provider__name="llama.cpp", gen_ai__request__model=MODEL_NAME,
              gen_ai__request__max_tokens=max_tokens, gen_ai__request__temperature=0.0,
              gen_ai__input__messages=json.dumps(
                  [msg(m["role"], m["content"]) for m in messages if m["role"] != "system"]),
              app__purpose=purpose, **extra) as s:
        out = model.create_chat_completion(
            messages=messages, temperature=0.0, max_tokens=max_tokens, grammar=grammar,
            logprobs=logprobs, top_logprobs=20 if logprobs else None)
        choice, usage = out["choices"][0], out["usage"]
        text = choice["message"]["content"]
        s.set_attribute("gen_ai.response.model", MODEL_NAME)
        s.set_attribute("gen_ai.output.messages", json.dumps([msg("assistant", text)]))
        s.set_attribute("gen_ai.response.finish_reasons", json.dumps([choice["finish_reason"]]))
        s.set_attribute("gen_ai.usage.input_tokens", usage["prompt_tokens"])
        s.set_attribute("gen_ai.usage.output_tokens", usage["completion_tokens"])
        s.set_attribute("gen_ai.usage.total_tokens", usage["total_tokens"])
        if choice["finish_reason"] == "length":
            s.set_attribute("app.truncated", True)
        return text, choice


def run_tool(conv, name, args, fn):
    """One tool call, one gen_ai.execute_tool span. Failures mark the span."""
    with span("execute_tool", f"execute_tool {name}", conv, gen_ai__tool__name=name,
              gen_ai__tool__call__arguments=json.dumps(args)) as s:
        try:
            result = fn()
        except Exception as exc:
            s.status = "error"
            s.set_attribute("error.type", type(exc).__name__)
            result = {"error": f"{type(exc).__name__}: {exc}"}
        s.set_attribute("gen_ai.tool.call.result", json.dumps(result))
        return result


SYSTEM = (
    "You are an agent that finds the submission deadline. Reply with one JSON object only.\n"
    'Tools: {"tool":"find_dates"} lists the dates in the text. '
    '{"tool":"convert_time","date_id":"d1"} converts one date to the user\'s time zone. '
    '{"tool":"final","answer":"..."} ends.'
)
GRAMMAR = r'''
root ::= "{\"tool\":\"find_dates\"}" | "{\"tool\":\"convert_time\",\"date_id\":\"d" [1-9] "\"}" | "{\"tool\":\"final\",\"answer\":\"" [^"\\\n]{1,80} "\"}"
'''


# The same grammar with the find_dates alternative removed.
GRAMMAR_AFTER_FIND = GRAMMAR.replace(r'"{\"tool\":\"find_dates\"}" | ', "")


def model_driven(conv, text, zone, use_grammar, no_repeat=False, code_answer=False, max_steps=4):
    grammar = LlamaGrammar.from_string(GRAMMAR, verbose=False) if use_grammar else None
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"Time zone: {zone}\nText: {text}"}]
    dates, converted = [], None
    for _ in range(max_steps):
        reply, _choice = chat(conv, messages, grammar=grammar, purpose="pick_tool")
        try:
            call = json.loads(reply.strip())
            name = call["tool"]
        except (ValueError, KeyError, TypeError) as exc:
            run_tool(conv, "parse_tool_call", {"reply": reply}, lambda: _raise(exc))
            return {"ok": False, "why": "unparseable tool call", "answer": reply}
        if name == "find_dates":
            result = dates = run_tool(conv, name, {}, lambda: find_dates(text))
            result = [{"id": d["id"], "clause": d["clause"]} for d in dates]
            if no_repeat:
                grammar = LlamaGrammar.from_string(GRAMMAR_AFTER_FIND, verbose=False)
        elif name == "convert_time":
            wanted = call.get("date_id")
            def convert():
                iso = next((d["iso"] for d in dates if d["id"] == wanted), None)
                if iso is None:
                    raise LookupError(f"no date {wanted}; call find_dates first")
                return convert_time(iso, zone)
            result = run_tool(conv, name, {"date_id": wanted, "to_zone": zone}, convert)
            if isinstance(result, str):
                converted = (wanted, result)
        elif name == "final":
            return {"ok": True, "date_id": converted and converted[0],
                    "local": converted and converted[1],
                    "answer": written(converted) if code_answer else str(call.get("answer"))}
        else:
            return {"ok": False, "why": f"unknown tool {name}", "answer": reply}
        messages += [{"role": "assistant", "content": reply},
                     {"role": "user", "content": f"Tool result: {json.dumps(result)}"}]
    return {"ok": False, "why": "step limit", "answer": written(converted) if code_answer else "",
            "date_id": converted and converted[0], "local": converted and converted[1]}


def written(converted):
    """The final sentence, taken from the tool result and never from the model."""
    return f"Deadline: {converted[1]}" if converted else "No date was converted, so no answer."


def _raise(exc):
    raise exc


def yes_probability(choice):
    """P(yes) / (P(yes) + P(no)) read from the first output token."""
    yes = no = 1e-9
    for top in choice["logprobs"]["content"][0]["top_logprobs"]:
        word = top["token"].strip().lower()
        if word == "yes":
            yes += math.exp(top["logprob"])
        elif word == "no":
            no += math.exp(top["logprob"])
    return yes / (yes + no)


# Invented for the prompt; none of these appear in cases.py.
EXAMPLES = [("The festival starts on 4 June 2030", "no"),
            ("Send your application by 9 June 2030", "yes"),
            ("Winners are told on 1 July 2030", "no"),
            ("Entries close 12 August 2030", "yes"),
            ("The workshop is on 3 May 2030", "no"),
            ("Upload your work before 8 May 2030", "yes")]


def judge_messages(clause, few_shot):
    if not few_shot:
        return [{"role": "user", "content": f'Sentence: "{clause}"\nIs this the last day to send in '
                                            "an entry? Answer yes or no."}]
    messages = []
    for sentence, label in EXAMPLES:
        messages += [{"role": "user", "content": sentence}, {"role": "assistant", "content": label}]
    return messages + [{"role": "user", "content": clause}]


def code_driven(conv, text, zone, few_shot, rules=False):
    dates = run_tool(conv, "find_dates", {}, lambda: find_dates(text))
    if not dates:
        return {"ok": False, "why": "no dates found", "answer": "No dates found."}
    scores = {}
    for d in dates:
        _, choice = chat(conv, judge_messages(d["clause"], few_shot), max_tokens=1,
                         logprobs=True, purpose="judge_date")
        scores[d["id"]] = round(yes_probability(choice), 4)
    best = max(dates, key=lambda d: scores[d["id"]])
    agree = None
    if rules:
        pick = run_tool(conv, "rule_pick", {}, lambda: rule_pick(dates))
        agree = pick == best["id"]
        best = next(d for d in dates if d["id"] == pick)
    local = run_tool(conv, "convert_time", {"date_id": best["id"], "to_zone": zone},
                     lambda: convert_time(best["iso"], zone))
    left = run_tool(conv, "time_left", {"date_id": best["id"], "now": NOW},
                    lambda: time_left(best["iso"], NOW))
    note = " (no time given; assumed 23:59 UTC)" if best["time_assumed"] else ""
    answer = f'Deadline: {local}{note}; {left}. From: "{best["clause"]}"'
    if agree is False:
        answer += "\nCheck this one: the rules and the model disagree. All dates found:"
        for d in dates:
            answer += f'\n  {convert_time(d["iso"], zone)}  <- "{d["clause"]}"'
    return {"ok": True, "date_id": best["id"], "local": local, "scores": scores,
            "agree": agree, "dates": dates, "answer": answer}


def states(answer, local):
    """Does the answer's first line give this conversion's date (any of five spellings)?

    Plain string matching on the date, not the time. Only the first line counts:
    v5 may list every date below its answer.
    """
    answer = answer.split("\n")[0]
    day = datetime.strptime(local.rsplit(" ", 1)[0], "%A %d %B %Y, %H:%M")
    forms = (local, day.strftime("%Y-%m-%d"), day.strftime("%d %B %Y"),
             day.strftime(f"{day.day} %B %Y"), day.strftime(f"%B {day.day}, %Y"))
    return any(f in answer for f in forms)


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


def turn_text(text, zone):
    return f"Time zone: {zone}\nText: {text}"


def ask(text, zone, version="v5", conv=None):
    """First turn of a conversation. It starts a new trace."""
    conv = conv or str(uuid.uuid4())
    # Without this, every conversation in one process joins the same trace.
    sentry_sdk.traces.new_trace()
    with span("invoke_agent", f"invoke_agent {AGENT}", conv,
              gen_ai__request__model=MODEL_NAME, app__version=version,
              gen_ai__input__messages=json.dumps([msg("user", turn_text(text, zone))])) as s:
        if version in ("v3", "v4", "v5"):
            out = code_driven(conv, text, zone, few_shot=version != "v3", rules=version == "v5")
        else:
            out = model_driven(conv, text, zone, use_grammar=version != "v1",
                               no_repeat=version in ("v2b", "v2c", "v2d"),
                               code_answer=version == "v2c")
        s.set_attribute("gen_ai.output.messages", json.dumps([msg("assistant", out["answer"])]))
        if not out["ok"]:
            s.status = "error"
            s.set_attribute("error.type", out["why"])
        # The check needs a tool result; a run that never converted a date is not checked.
        if version in ("v2c", "v2d") and out.get("local"):
            out["verified"] = verify_answer(conv, out["local"], out["answer"], s)
        out["history"] = [msg("user", turn_text(text, zone)), msg("assistant", out["answer"])]
        return out


def follow_up(previous, zone, conv, version="v5"):
    """A later turn: same date, another time zone. Reuses the choice, so no model call.

    It stays in the first turn's trace and carries the same conversation id.
    """
    best = next(d for d in previous["dates"] if d["id"] == previous["date_id"])
    history = previous["history"] + [msg("user", f"Time zone: {zone}\nSame announcement.")]
    with span("invoke_agent", f"invoke_agent {AGENT}", conv, app__version=version,
              gen_ai__input__messages=json.dumps(history)) as s:
        local = run_tool(conv, "convert_time", {"date_id": best["id"], "to_zone": zone},
                         lambda: convert_time(best["iso"], zone))
        answer = f"Deadline: {local}"
        s.set_attribute("gen_ai.output.messages", json.dumps([msg("assistant", answer)]))
        return {**previous, "local": local, "answer": answer,
                "history": history + [msg("assistant", answer)]}


def main():
    global NOW
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", help="text file with the announcement")
    p.add_argument("--zone", nargs="+", default=["Australia/Sydney"],
                   help="one or more zones; extra zones are follow-up turns in one conversation")
    p.add_argument("--version", default="v5", choices=["v1", "v2", "v2b", "v2c", "v2d", "v3", "v4", "v5"])
    p.add_argument("--now", default=NOW)
    a = p.parse_args()
    NOW = a.now
    init_sentry()
    conv = str(uuid.uuid4())
    out = None
    for zone in a.zone:
        if out and out.get("dates") and out.get("date_id"):
            out = follow_up(out, zone, conv, a.version)
        else:
            out = ask(open(a.file).read().strip(), zone, a.version, conv)
        print(out["answer"])
    sentry_sdk.flush(10)


if __name__ == "__main__":
    main()
