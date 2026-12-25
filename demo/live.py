"""Run one version of the agent on one announcement and print each span as it ends.

    python demo/live.py v2b demo/sydney.txt [conversation-id]

With SENTRY_DSN set the same spans also go to Sentry; without it they stay local.
"""
import os
import sys
import uuid
from contextlib import contextmanager

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sentry_sdk
import agent
import run_eval

version, path = sys.argv[1:3]
conv = sys.argv[3] if len(sys.argv) > 3 else str(uuid.uuid4())
real_span = agent.span


@contextmanager
def shown(op, name, conv, **attrs):
    with real_span(op, name, conv, **attrs) as s:
        yield s
        a = s.get_attributes()
        failed = str(s.status).lower().endswith("error")
        detail = ""
        if op == "chat":
            detail = f'in={a["gen_ai.usage.input_tokens"]} out={a["gen_ai.usage.output_tokens"]}'
        elif op == "execute_tool" and "convert_time" in name:
            detail = a["gen_ai.tool.call.result"]
        if failed:
            detail = a.get("error.type", "")
        colour = "\033[1;31m" if failed else "\033[32m"
        indent = "" if op == "invoke_agent" else "  "
        label = indent + name.replace("-Instruct.Q4_1", "")
        print(f'{colour}{"ERROR" if failed else "ok   "}\033[0m {label:<34} {detail}', flush=True)


agent.span = shown
agent.init_sentry(None if os.environ.get("SENTRY_DSN") else run_eval.LocalTransport())
agent.llm()
out = agent.ask(open(path).read().strip(), "Australia/Sydney", version, conv)
print("\nANSWER:", out["answer"] or "(none: step limit reached)", flush=True)
sentry_sdk.flush(10)
