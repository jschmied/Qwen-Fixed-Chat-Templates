#!/usr/bin/env python3
"""Verify each fix in chat_template.jinja, and that nothing upstream regressed.

Run:  python3 test_template.py [path-to-template] [path-to-upstream-for-comparison]
"""
import sys
from jinja2 import Environment, BaseLoader

TPL = sys.argv[1] if len(sys.argv) > 1 else "chat_template.jinja"

def make(path):
    env = Environment(loader=BaseLoader())
    def raise_exception(m): raise ValueError(m)
    env.globals["raise_exception"] = raise_exception
    return env.from_string(open(path).read())

t = make(TPL)
U = [{"role": "user", "content": "Fix the bug."}]
ok = fail = 0

def check(name, cond, detail=""):
    global ok, fail
    if cond: print(f"  PASS  {name}"); ok += 1
    else:    print(f"  FAIL  {name}  {detail}"); fail += 1

def render(**kw):
    return t.render(add_generation_prompt=True, **kw)

XH = "Reasoning effort is set to xhigh"
HI = "Reasoning effort is set to high"
LO = "Reasoning effort is set to low"

# FIX 1 — default is medium (no instruction injected)
r = render(messages=U)
check("default effort = medium (no instruction injected)", XH not in r and LO not in r, r[:80])

# FIX 2 — full vocabulary, mapped monotonically, never upward
check("minimal -> low  (NOT xhigh)",  LO in render(messages=U, reasoning_effort="minimal"))
check("low     -> low",               LO in render(messages=U, reasoning_effort="low"))
check("medium  -> no instruction",    XH not in render(messages=U, reasoning_effort="medium")
                                      and LO not in render(messages=U, reasoning_effort="medium"))
check("high    -> high (own level, NOT xhigh)",
      HI in render(messages=U, reasoning_effort="high")
      and XH not in render(messages=U, reasoning_effort="high"))
check("xhigh   -> xhigh",             XH in render(messages=U, reasoning_effort="xhigh"))
check("max     -> xhigh",             XH in render(messages=U, reasoning_effort="max"))

# The ladder must be monotonic AND distinct: low < medium < high < xhigh.
# 'medium' injects nothing, so a bare substring test would match it against everything.
levels = {e: render(messages=U, reasoning_effort=e) for e in ("low", "medium", "high", "xhigh")}
check("four distinct rendered levels", len(set(levels.values())) == 4)
check("medium alone injects no instruction",
      not any(s in levels["medium"] for s in (LO, HI, XH)))

# FIX 8 — high carries a termination cue without xhigh's open-endedness
check("high instruction ties length to difficulty",
      "proportionate to the difficulty" in levels["high"])
check("high instruction has a stop condition",
      "as soon as it is settled" in levels["high"])

# FIX 9 — xhigh curbs verbosity (restating/re-deriving is the observed failure mode)
check("xhigh instruction curbs verbosity",
      "not restating or re-deriving" in levels["xhigh"])

# 'none' disables thinking entirely
r = render(messages=U, reasoning_effort="none")
check("none    -> thinking off (empty think block)", "<think>\n\n</think>" in r)

# Unknown value must NOT raise and must NOT resolve upward
try:
    r = render(messages=U, reasoning_effort="bogus")
    check("unknown effort -> medium, no exception", XH not in r and LO not in r)
except Exception as e:
    check("unknown effort -> medium, no exception", False, f"raised {e}")

# FIX 3 — xhigh carries a terminating condition
check("xhigh instruction has a stop condition",
      "before the response limit" in render(messages=U, reasoning_effort="xhigh"))

# FIX 4 — enable_thinking=false still honoured
check("enable_thinking=false -> empty think block",
      "<think>\n\n</think>" in render(messages=U, enable_thinking=False))

# FIX 5 — tool arguments as a JSON string must not raise
msgs = [{"role": "user", "content": "weather?"},
        {"role": "assistant", "content": "",
         "tool_calls": [{"type": "function", "function": {"name": "get_weather",
                                                          "arguments": '{"city": "Berlin"}'}}]}]
try:
    r = render(messages=msgs)
    check("tool args as JSON string accepted", "get_weather" in r and "Berlin" in r)
except Exception as e:
    check("tool args as JSON string accepted", False, f"raised {e}")

# dict arguments must still work (regression)
msgs2 = [{"role": "user", "content": "weather?"},
         {"role": "assistant", "content": "",
          "tool_calls": [{"type": "function", "function": {"name": "get_weather",
                                                           "arguments": {"city": "Berlin"}}}]}]
r = render(messages=msgs2)
check("tool args as dict still work (regression)",
      "<function=get_weather>" in r and "<parameter=city>" in r)

# FIX 6 — conversation starting with a tool message
try:
    r = render(messages=[{"role": "tool", "content": "result"}])
    check("tool-first message opens <|im_start|>user", "<|im_start|>user" in r, r[:120])
except Exception as e:
    check("tool-first message opens <|im_start|>user", False, f"raised {e}")

# FIX 7 — system message mid-conversation must not raise
try:
    r = render(messages=[{"role": "user", "content": "hi"},
                         {"role": "system", "content": "new rules"},
                         {"role": "user", "content": "again"}])
    check("mid-conversation system message renders", "new rules" in r)
except Exception as e:
    check("mid-conversation system message renders", False, f"raised {e}")

# Regressions: core behaviours preserved
r = render(messages=[{"role": "system", "content": "You are helpful."}] + U)
check("leading system message still merged", "You are helpful." in r)
r = render(messages=U, tools=[{"type": "function", "function": {"name": "f", "parameters": {}}}])
check("tools still render XML contract", "<tool_call>" in r and "<function=" in r)
check("generation prompt still opens <think>", render(messages=U).rstrip().endswith("<think>"))

print(f"\n  {ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
