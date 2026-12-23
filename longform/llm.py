"""Claude calls for the whole pipeline, through your Claude subscription or the API.

Two ways to reach Claude, tried in this order (LLM_BACKEND=auto, the default):
1. Claude Code ("claude -p"), signed in with your Pro/Max subscription through the
   CLAUDE_CODE_OAUTH_TOKEN secret (made once with `claude setup-token`). Uses your plan's
   usage, no API bill. Runs with no tools and our own system prompt: a plain Claude call.
2. The API, with ANTHROPIC_API_KEY. Used when there's no subscription token, and as the
   fallback when a Claude Code call fails (e.g. your plan's usage limit is reached); after
   two failures in a row the rest of the run sticks to the API. Without an API key there is
   nothing to stick to, so every call goes on trying Claude Code.
LLM_BACKEND=api or claude-code forces one.

web=True lets Claude search and read the web (research for the news and Joshua Project
videos): Claude Code's WebSearch/WebFetch tools, or the API's server-side web_search and
web_fetch tools.

Three model tiers: CLAUDE_MODEL_PLAN (Opus) for the outline, packaging and thumbnail pick
(ask(..., plan=True)); CLAUDE_MODEL writes and fact-checks; CLAUDE_MODEL_LIGHT (Haiku, about 20x
cheaper on the API) does the simple calls, like choosing photos (ask(..., light=True)).
"""
import json
import os
import re
import shutil
import subprocess
import time

from .config import CLAUDE_EFFORT, CLAUDE_MODEL, CLAUDE_MODEL_LIGHT, CLAUDE_MODEL_PLAN, LLM_BACKEND

_client = None
_cc_failures = 0  # consecutive Claude Code failures this run
# Every call's token use this run (see record_usage); __main__ saves it as the episode's usage.json.
USAGE = []
STAGE = {"name": ""}


def _note(backend: str, model: str, usage, cost=None, web_requests=0):
    u = usage if isinstance(usage, dict) else (usage.model_dump() if hasattr(usage, "model_dump") else {})
    USAGE.append({"stage": STAGE["name"], "backend": backend, "model": model,
                  "input": (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0),
                  "cached": u.get("cache_read_input_tokens") or 0,   # part of input, read from the prompt cache
                  "output": u.get("output_tokens") or 0,
                  "web_searches": (u.get("server_tool_use") or {}).get("web_search_requests", 0) or web_requests,
                  "cost_usd": cost})


def _get_client():
    global _client
    if _client is None:
        import anthropic

        _client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    return _client


# Server-side web tools for the API (dynamic filtering versions, for current Sonnet/Opus).
WEB_TOOLS = [{"type": "web_search_20260209", "name": "web_search", "max_uses": 15},
             {"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": 10}]


_PLAN = {"on": False}   # set by ask(plan=True) for the length of one call


# How hard Claude thinks (thinking counts as output, the dearest part of the plan's usage). The writing
# and the checking of facts at CLAUDE_EFFORT; looking at frames and rewriting a shot, and smoothing the
# script's lines, at medium; the light model's simple picks at low.
EFFORT_BY_STAGE = {"visual check": "medium", "visual repair": "medium", "humanize": "medium"}


def _effort(light: bool) -> str:
    return "low" if light else EFFORT_BY_STAGE.get(STAGE["name"], CLAUDE_EFFORT)


def _model(light: bool) -> str:
    return CLAUDE_MODEL_LIGHT if light else (CLAUDE_MODEL_PLAN if _PLAN["on"] else CLAUDE_MODEL)


def _api_web(system: str, user, max_tokens: int) -> str:
    """One answer with web search and fetch: the server runs the searches; a paused turn
    (pause_turn) is resumed a few times. The reply is the text after the last tool result."""
    messages = [{"role": "user", "content": user}]
    for _ in range(6):
        with _get_client().beta.messages.stream(
                model=CLAUDE_MODEL, max_tokens=max(max_tokens, 32000), system=system, messages=messages,
                tools=WEB_TOOLS, output_config={"effort": _effort(False)},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default") as stream:
            msg = stream.get_final_message()
        _note("api", CLAUDE_MODEL, msg.usage)
        if msg.stop_reason == "refusal":
            raise RuntimeError(f"Claude declined: {getattr(msg.stop_details, 'explanation', '') or 'no reason given'}")
        if msg.stop_reason != "pause_turn":
            break
        messages = messages + [{"role": "assistant", "content": msg.content}]   # a second pause keeps the first one's work
    blocks = list(msg.content)
    last_tool = max((i for i, b in enumerate(blocks) if getattr(b, "type", "").endswith("_tool_result")), default=-1)
    return "".join(b.text for b in blocks[last_tool + 1:] if getattr(b, "type", "") == "text")


def _api(system: str, user, max_tokens: int, light: bool, web: bool = False) -> str:
    if web:
        return _api_web(system, user, max_tokens)
    if light:
        # Haiku: no server-side fallback (it doesn't take one); low effort is plenty here.
        with _get_client().messages.stream(
                model=CLAUDE_MODEL_LIGHT, max_tokens=max_tokens, system=system,
                messages=[{"role": "user", "content": user}], output_config={"effort": "low"}) as stream:
            msg = stream.get_final_message()
    else:
        # Streamed: long replies (a chapter of a script) would trip the SDK's non-streaming
        # time limit. "fallbacks": if a safety classifier declines (rare for this content), the
        # API retries on a fallback model in the same call.
        with _get_client().beta.messages.stream(
                model=_model(False), max_tokens=max_tokens, system=system,
                messages=[{"role": "user", "content": user}], output_config={"effort": _effort(False)},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default") as stream:
            msg = stream.get_final_message()
    _note("api", _model(light), msg.usage)
    if msg.stop_reason == "refusal":
        raise RuntimeError(f"Claude declined: {getattr(msg.stop_details, 'explanation', '') or 'no reason given'}")
    if msg.stop_reason == "max_tokens":
        print(f"Warning: Claude's reply hit the max_tokens limit ({max_tokens}) and was cut off", flush=True)
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


def _claude_bin():
    return shutil.which("claude")


def _claude_code(system: str, user, max_tokens: int, light: bool, web: bool = False) -> str:
    """One prompt through Claude Code on the subscription: no tools (or only WebSearch and
    WebFetch with web=True), our system prompt, the message (text and images) sent as stream-json."""
    blocks = user if isinstance(user, list) else [{"type": "text", "text": user}]
    message = json.dumps({"type": "user", "message": {"role": "user", "content": blocks}})
    # Claude Code prefers an API key when one is set; leave it out so the plan is used.
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    cmd = [_claude_bin(), "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
           "--model", _model(light), "--effort", _effort(light), "--system-prompt", system,
           "--tools", "WebSearch,WebFetch" if web else "", "--no-session-persistence"]
    if web:
        cmd += ["--allowedTools", "WebSearch,WebFetch"]
    r = subprocess.run(cmd, input=message + "\n", capture_output=True, text=True, env=env, timeout=1200)
    result, searches = None, 0
    for line in r.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "result":
            result = event
        elif event.get("type") == "assistant":   # Claude Code's own web searches aren't in its usage numbers
            searches += sum(1 for c in (event.get("message") or {}).get("content") or []
                            if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") == "WebSearch")
    if not result or result.get("is_error") or result.get("subtype") not in (None, "success"):
        detail = ((result or {}).get("result") or "; ".join((result or {}).get("errors") or [])
                  or (r.stderr or r.stdout)[-600:] or f"exit code {r.returncode}")
        raise RuntimeError(f"Claude Code: {detail}")
    _note("claude-code", _model(light), result.get("usage") or {}, result.get("total_cost_usd"), web_requests=searches)
    return result.get("result") or ""


def _backends() -> list:
    """[(name, function)] in the order to try them."""
    have_cc = bool(os.getenv("CLAUDE_CODE_OAUTH_TOKEN")) and bool(_claude_bin())
    have_api = bool(os.getenv("ANTHROPIC_API_KEY"))
    if LLM_BACKEND == "api":
        return [("API", _api)]
    if LLM_BACKEND in ("claude-code", "claude_code", "subscription"):
        return [("Claude Code", _claude_code)]
    order = []
    if have_cc and (_cc_failures < 2 or not have_api):
        order.append(("Claude Code", _claude_code))
    if have_api or not order:
        order.append(("API", _api))
    return order


def ask(system: str, user, max_tokens: int = 4000, light: bool = False, web: bool = False, plan: bool = False) -> str:
    """plan=True: the planning model (Opus) instead of the writing model."""
    _PLAN["on"] = plan and not light and not web
    try:
        return _ask(system, user, max_tokens, light, web)
    finally:
        _PLAN["on"] = False


RETRY_WAIT = 30   # seconds before the one more try a passing failure gets when there is no API key to turn to
# Trying again can't help with these, or would cost as long again as the first try did.
_LASTING = re.compile(r"\blimit\b|quota|credit|billing|/login|unauthori|authenticat|api key|invalid|selected model|too long|timed out|policy|not found|No such file", re.I)


def _ask(system: str, user, max_tokens: int, light: bool, web: bool) -> str:
    """`user` is a string, or a list of content blocks (text and images, see image_block).
    light=True: the cheaper model, for simple jobs. web=True: Claude may search and read the web."""
    global _cc_failures
    errors, order = [], _backends()
    if [n for n, _ in order] == ["Claude Code"]:   # nothing to fall back on: an overload or a lost connection would end the run
        order = order * 2
    for name, fn in order:
        if errors and len(order) == 2 and order[0] == order[1]:
            if _LASTING.search(errors[0]) or _cc_failures > 3:   # (Claude is down: the steps that can do without it go on)
                break
            time.sleep(RETRY_WAIT)
        try:
            text = fn(system, user, max_tokens, light, web) if web else fn(system, user, max_tokens, light)
            if name == "Claude Code":
                _cc_failures = 0
            return text
        except Exception as e:
            why = str(e) or repr(e)   # (some errors have no text of their own)
            errors.append(f"{name}: {why}")
            if name == "Claude Code":
                _cc_failures += 1
                print(f"Claude Code call failed ({why[:300]})" + ("; trying the API" if os.getenv("ANTHROPIC_API_KEY") else ""), flush=True)
    raise RuntimeError("; ".join(errors) or "No way to reach Claude: set CLAUDE_CODE_OAUTH_TOKEN or ANTHROPIC_API_KEY")


def parse_json(text: str):
    """The JSON in a reply. Claude sometimes writes prose (with [markdown](links)) before it, so
    every { and [ is tried as a start and the longest value that parses wins. A reply that was cut
    off (or broken) in the middle of its JSON is an error, not the one piece of it that still parses."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.M).strip()
    dec = json.JSONDecoder(strict=False)   # strict=False tolerates raw newlines inside strings
    try:
        val, end = dec.raw_decode(text)
        if isinstance(val, dict) or (isinstance(val, list) and end == len(text)):
            return val   # raw_decode stops at the end of the value: a note after it is fine
    except ValueError:
        pass
    best, broken, at = None, None, 0
    for m in re.finditer(r"[{\[]", text):
        if m.start() < at:   # inside a value already read
            continue
        try:
            val, at = dec.raw_decode(text, m.start())
        except ValueError:
            if broken is None and re.match(r"(\[\s*)?\{\s*\"[^\"]*\"\s*:", text[m.start():]):
                broken = m.start()   # it began like the JSON asked for
            continue
        if isinstance(val, (dict, list)) and val and (best is None or at - m.start() > best[1]):
            best = (val, at - m.start(), m.start())
    if best and (broken is None or best[2] < broken):
        return best[0]
    raise ValueError(f"no JSON found in the reply ({len(text)} characters)")


def cached(shared: str, rest: str) -> list:
    """A message whose first part is the same across several calls (an outline, a fact sheet, the
    rules), marked for the prompt cache, so the calls after the first read it from the cache
    instead of sending it again. The marker lasts an hour: Claude Code marks its own cache points
    with an hour, and the API refuses a shorter mark ahead of a longer one. The first part must be
    over about a thousand tokens to be cached at all."""
    return [{"type": "text", "text": shared, "cache_control": {"type": "ephemeral", "ttl": "1h"}},
            {"type": "text", "text": rest}]


def _text_of(user) -> str:
    """The text of a message (a string, or text blocks); '' if it holds anything else."""
    if isinstance(user, str):
        return user
    if all(isinstance(b, dict) and b.get("type") == "text" for b in user):
        return "".join(b["text"] for b in user)
    return ""


def image_block(path, max_side: int = 512) -> dict:
    """An image content block for ask()/ask_json(): the picture shrunk to max_side px as JPEG
    (enough to judge what's in it, and cheap: roughly (w*h)/750 tokens)."""
    import base64
    import io

    from PIL import Image

    im = Image.open(path).convert("RGB")
    im.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=80)
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                        "data": base64.b64encode(buf.getvalue()).decode()}}


def ask_json(system: str, user, max_tokens: int = 8000, light: bool = False, web: bool = False, plan: bool = False):
    """Ask for JSON, retrying once. The token budget has a floor so thinking plus the reply
    isn't truncated."""
    max_tokens = max(max_tokens, 16000)
    text = ask(system, user, max_tokens, light, web, plan)
    try:
        return parse_json(text)
    except Exception as e:
        print(f"JSON parse failed: {e}\nRaw reply, first 500 chars: {text[:500]!r}", flush=True)
    asked = _text_of(user)
    if asked and text.strip():
        # The answer is there but not as JSON (usually prose after a web search): have it rewritten
        # as JSON, without searching again, rather than redoing the whole call.
        try:
            return parse_json(ask(system, "This was asked for:\n" + asked[-12000:] + "\n\nThe answer came back as prose. "
                                  "Rewrite it as the JSON asked for, keeping every finding, URL and number. Reply with "
                                  "the JSON only.\n\nThe answer:\n" + text, max_tokens, light, False, plan))
        except Exception as e:
            print(f"JSON rewrite failed: {e}; asking again", flush=True)
    return parse_json(ask(system, user, max_tokens, light, web, plan))


def require():
    """Stop the run when a way to reach Claude is configured but doesn't work here (the token is
    set but the claude command isn't installed): every Claude step would otherwise be skipped
    without a word, as the visual check and the thumbnail ranking once were."""
    if LLM_BACKEND == "none":
        return
    if os.getenv("CLAUDE_CODE_OAUTH_TOKEN") and not _claude_bin() and not os.getenv("ANTHROPIC_API_KEY"):
        raise SystemExit("CLAUDE_CODE_OAUTH_TOKEN is set but the claude command isn't installed on this machine "
                         "(npm install -g @anthropic-ai/claude-code)")
    if os.getenv("GITHUB_ACTIONS") and not available():
        raise SystemExit("No way to reach Claude on this machine (CLAUDE_CODE_OAUTH_TOKEN or ANTHROPIC_API_KEY)")


def available() -> bool:
    """Whether a way to reach Claude that LLM_BACKEND allows is configured (none turns Claude off)."""
    if LLM_BACKEND == "none":
        return False
    api = bool(os.getenv("ANTHROPIC_API_KEY"))
    code = bool(os.getenv("CLAUDE_CODE_OAUTH_TOKEN")) and bool(_claude_bin())
    return api if LLM_BACKEND == "api" else code if LLM_BACKEND in ("claude-code", "claude_code", "subscription") else api or code
