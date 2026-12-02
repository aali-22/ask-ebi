"""Model backends behind one interface, so the agent loop, tools and validator are the same whatever runs the model.

- ClaudeCli: the local Claude Code CLI on a Claude subscription login (`claude -p`, structured JSON output). Zero API
  spend; used for development and every eval run. Tool calls are returned as JSON and executed by our loop.
- AnthropicApi: the Messages API with native tool use (strict schemas) through the official SDK. For a hosted deploy;
  needs ANTHROPIC_API_KEY (or an `ant auth login` profile).
- Chain: tries providers in order and puts one on cooldown when it hits a usage limit or is logged out.
- Scripted: replays fixed steps, for tests (never calls a model).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from askebi import config
from askebi.agent.answer import ANSWER_SCHEMA
from askebi.tools import TOOL_SPECS, ToolCall

KEY_VARS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY")
ARG_OF = {"run_sql": "sql", "search_docs": "query", "find_player": "name", "find_team": "name"}
# list prices per million tokens (input, output), for reporting cost per question; cache reads at 0.1x input
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50),
          "claude-fable-5-2": (8.0, 40.0)}


class ProviderUnavailable(Exception):
    def __init__(self, message: str, kind: str = "other", until: float | None = None):
        super().__init__(message)
        self.kind, self.until = kind, until


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_write: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0


@dataclass
class Step:
    tool_calls: list[tuple[str, dict]] = field(default_factory=list)
    final: dict | None = None
    usage: Usage = field(default_factory=Usage)
    provider: str = ""
    error: str | None = None


def step_schema(tools: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "tool_calls": {"type": "array", "items": {
                "type": "object",
                "properties": {"tool": {"type": "string", "enum": tools}, "sql": {"type": ["string", "null"]},
                               "query": {"type": ["string", "null"]}, "name": {"type": ["string", "null"]}},
                "required": ["tool", "sql", "query", "name"], "additionalProperties": False}},
            "final": {"anyOf": [{"type": "null"}, ANSWER_SCHEMA]},
        },
        "required": ["tool_calls", "final"],
        "additionalProperties": False,
    }


def tool_protocol(tools: list[str]) -> str:
    lines = ["", "HOW TO USE TOOLS: there are no native tool calls in this session. To use a tool, write the call into the "
                 "tool_calls field of your JSON reply. The system runs it and sends the result in the next message. The "
                 "tools below are always available this way.", "TOOLS:"]
    for t in tools:
        spec = TOOL_SPECS[t]
        arg = ARG_OF[t]
        lines.append(f"- {t}({arg}): {spec['description']} {arg}: {spec['params'][arg]}")
    lines += ["Each reply is JSON with either tool_calls (1 to 4 calls, final = null) or final (your answer, "
              "tool_calls = []). In a tool call set only that tool's own argument field; the others are null. "
              "Start by calling tools; give final only after you have the query results you need."]
    return "\n".join(lines)


def classify(text: str) -> tuple[str, float | None]:
    t = text.lower()
    if re.search(r"usage limit|limit reached|hit your .*limit|rate.?limit|quota|\b429\b|too many requests|overloaded", t):
        m = re.search(r"in (\d+)\s*(second|minute|min|hour|hr)", t)
        until = time.time() + int(m.group(1)) * {"second": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600}[m.group(2)] \
            if m else time.time() + 1800
        return "limit", until
    if re.search(r"log ?in|logged out|not logged|credential|401|unauthori[sz]ed|invalid api key", t):
        return "auth", time.time() + 3600
    return "other", None


# ---------------------------------------------------------------------------------------------------------------
# Claude Code CLI


class ClaudeCli:
    def __init__(self, name: str = "claude", config_dir: str | None = None, model: str = config.MODEL,
                 effort: str = "medium", timeout_s: float = 240):
        self.name, self.config_dir, self.model, self.effort, self.timeout_s = name, config_dir, model, effort, timeout_s

    def available(self) -> bool:
        return not self.config_dir or Path(self.config_dir).expanduser().exists()

    def complete(self, system: str, prompt: str, schema: dict) -> tuple[dict, Usage]:
        """One structured call. Raises ProviderUnavailable on limits, auth or failures."""
        env = {k: v for k, v in os.environ.items() if k not in KEY_VARS}  # never bill a paid API
        if self.config_dir:
            env["CLAUDE_CONFIG_DIR"] = str(Path(self.config_dir).expanduser())
        cmd = ["claude", "-p", "--model", self.model, "--effort", self.effort, "--tools", "", "--strict-mcp-config",
               "--no-session-persistence", "--setting-sources", "", "--system-prompt", system,
               "--json-schema", json.dumps(schema), "--output-format", "json"]
        t0 = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix="askebi-") as cwd:
            try:
                p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=self.timeout_s,
                                   cwd=cwd, env=env)
            except subprocess.TimeoutExpired:
                raise ProviderUnavailable(f"{self.name}: timed out after {self.timeout_s:.0f}s", "timeout")
            except FileNotFoundError:
                raise ProviderUnavailable(f"{self.name}: claude CLI not installed", "missing")
        latency = (time.perf_counter() - t0) * 1000
        try:
            d = json.loads(p.stdout)
        except ValueError:
            kind, until = classify(p.stdout + p.stderr)
            raise ProviderUnavailable(f"{self.name}: {(p.stderr or p.stdout)[:300]}", kind, until)
        if d.get("is_error") or d.get("structured_output") is None:
            msg = str(d.get("result") or d.get("subtype") or "no structured output")
            kind, until = classify(msg)
            raise ProviderUnavailable(f"{self.name}: {msg[:300]}", kind, until)
        u = d.get("usage") or {}
        usage = Usage(input_tokens=u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
                      + u.get("cache_read_input_tokens", 0), output_tokens=u.get("output_tokens", 0),
                      cache_read=u.get("cache_read_input_tokens", 0), cache_write=u.get("cache_creation_input_tokens", 0),
                      cost_usd=float(d.get("total_cost_usd") or 0.0), latency_ms=round(latency, 1))
        return d["structured_output"], usage


class CliSession:
    """Keeps the transcript and renders it as the prompt each step (the CLI call itself is stateless)."""

    def __init__(self, chain: "Chain", system: str, question: str, tools: list[str]):
        self.chain, self.tools = chain, tools
        self.system = system + "\n" + tool_protocol(tools)
        self.schema = step_schema(tools)
        self.parts = [f"QUESTION: {question}"]
        self.n = 0

    def step(self, results: list[ToolCall] | None = None, note: str | None = None) -> Step:
        if results:
            for i, r in enumerate(results, 1):
                self.parts.append(f"RESULT {self.n}.{i} ({r.name}):\n{r.text}")
        if note:
            self.parts.append(f"NOTE FROM THE SYSTEM: {note}")
        self.n += 1
        prompt = "\n\n".join(self.parts) + "\n\nYour next step: call tools, or give the final answer."
        out, usage, provider = self.chain.complete(self.system, prompt, self.schema)
        calls = []
        for c in (out.get("tool_calls") or [])[:4]:
            name = c.get("tool")
            if name in ARG_OF:
                calls.append((name, {ARG_OF[name]: c.get(ARG_OF[name]) or ""}))
        final = out.get("final")
        if final is not None:
            self.parts.append(f"STEP {self.n}: you answered\n{json.dumps(final)}")
        elif calls:
            shown = "\n".join(f"  {n}({json.dumps(a)[1:-1]})" for n, a in calls)
            self.parts.append(f"STEP {self.n}: you called\n{shown}")
        return Step(tool_calls=[] if final else calls, final=final, usage=usage, provider=provider)


# ---------------------------------------------------------------------------------------------------------------
# Anthropic Messages API (official SDK)


def api_tools(tools: list[str]) -> list[dict]:
    out = []
    for t in tools:
        spec, arg = TOOL_SPECS[t], ARG_OF[t]
        out.append({"name": t, "description": spec["description"], "strict": True,
                    "input_schema": {"type": "object", "properties": {arg: {"type": "string",
                                                                           "description": spec["params"][arg]}},
                                     "required": [arg], "additionalProperties": False}})
    out.append({"name": "submit_answer", "strict": True, "input_schema": ANSWER_SCHEMA,
                "description": "Submit your final answer. Call this exactly once, when you are done."})
    return out


class AnthropicApi:
    def __init__(self, model: str = config.MODEL, effort: str = "medium"):
        self.name, self.model, self.effort = "anthropic", model, effort
        self._client = None

    def available(self) -> bool:
        return True

    @property
    def client(self):
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic()
        return self._client

    def create(self, **kw):
        import anthropic

        kw.setdefault("output_config", {"effort": self.effort})
        try:
            return self.client.beta.messages.create(model=self.model, max_tokens=16000,
                                                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw)
        except anthropic.RateLimitError as e:
            raise ProviderUnavailable(f"anthropic: {e.message}", "limit", time.time() + 60)
        except anthropic.AuthenticationError as e:
            raise ProviderUnavailable(f"anthropic: {e.message}", "auth", time.time() + 3600)
        except anthropic.APIStatusError as e:
            raise ProviderUnavailable(f"anthropic: {e.status_code} {e.message}", "other")
        except anthropic.APIConnectionError as e:
            raise ProviderUnavailable(f"anthropic: connection error {e}", "other")

    def usage(self, resp, latency_ms: float) -> Usage:
        u = resp.usage
        inp, out = PRICES.get(self.model, (0.0, 0.0))
        read, write = u.cache_read_input_tokens or 0, u.cache_creation_input_tokens or 0
        cost = (u.input_tokens * inp + write * inp * 1.25 + read * inp * 0.1 + u.output_tokens * out) / 1e6
        return Usage(input_tokens=u.input_tokens + read + write, output_tokens=u.output_tokens, cache_read=read,
                     cache_write=write, cost_usd=round(cost, 6), latency_ms=round(latency_ms, 1))

    def complete(self, system: str, prompt: str, schema: dict) -> tuple[dict, Usage]:
        t0 = time.perf_counter()
        resp = self.create(system=system, messages=[{"role": "user", "content": prompt}],
                           output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}})
        text = next((b.text for b in resp.content if b.type == "text"), "{}")
        return json.loads(text), self.usage(resp, (time.perf_counter() - t0) * 1000)


class ApiSession:
    def __init__(self, backend: AnthropicApi, system: str, question: str, tools: list[str]):
        self.b, self.system, self.tools = backend, system, api_tools(tools)
        self.messages: list[dict] = [{"role": "user", "content": question}]
        self.pending: list[str] = []

    def step(self, results: list[ToolCall] | None = None, note: str | None = None) -> Step:
        content: list[dict] = []
        for tid, r in zip(self.pending, results or []):
            content.append({"type": "tool_result", "tool_use_id": tid, "content": r.text, "is_error": bool(r.error)})
        if note:
            content.append({"type": "text", "text": note})
        if content:
            self.messages.append({"role": "user", "content": content})
        t0 = time.perf_counter()
        resp = self.b.create(system=self.system, tools=self.tools, messages=self.messages,
                             thinking={"type": "adaptive"})
        usage = self.b.usage(resp, (time.perf_counter() - t0) * 1000)
        self.messages.append({"role": "assistant", "content": resp.content})  # thinking blocks kept as returned
        if resp.stop_reason == "refusal":
            return Step(final={"status": "cannot_answer", "answer": "The model declined this request.", "value": None,
                               "unit": None, "evidence": [], "sources": [], "caveats": "refusal"},
                        usage=usage, provider="anthropic")
        uses = [b for b in resp.content if b.type == "tool_use"]
        final = next((b.input for b in uses if b.name == "submit_answer"), None)
        calls = [(b.name, dict(b.input)) for b in uses if b.name != "submit_answer"]
        self.pending = [b.id for b in uses if b.name != "submit_answer"]
        return Step(tool_calls=[] if final else calls, final=final, usage=usage, provider="anthropic")


# ---------------------------------------------------------------------------------------------------------------
# provider chain


_cooldown: dict[str, float] = {}
_lock = threading.Lock()


class Chain:
    def __init__(self, providers: list[str] | None = None, model: str = config.MODEL, effort: str = "medium"):
        self.model, self.effort = model, effort
        self.backends = []
        for p in providers or config.PROVIDERS:
            if p == "claude":
                self.backends.append(ClaudeCli("claude", model=model, effort=effort))
            elif p == "claude-b":
                self.backends.append(ClaudeCli("claude-b", config_dir=config.CLAUDE_B_DIR, model=model, effort=effort))
            elif p == "anthropic":
                self.backends.append(AnthropicApi(model=model, effort=effort))
        self.backends = [b for b in self.backends if b.available()]
        if not self.backends:
            raise ProviderUnavailable("no model backend is available", "missing")

    def complete(self, system: str, prompt: str, schema: dict) -> tuple[dict, Usage, str]:
        errors = []
        for b in self.backends:
            with _lock:
                if _cooldown.get(b.name, 0) > time.time():
                    continue
            for attempt in range(2):
                try:
                    out, usage = b.complete(system, prompt, schema)
                    return out, usage, b.name
                except ProviderUnavailable as e:
                    errors.append(str(e))
                    if e.kind in ("limit", "auth", "missing"):
                        with _lock:
                            _cooldown[b.name] = e.until or time.time() + 1800
                        break
        raise ProviderUnavailable("all providers failed: " + " | ".join(errors[-3:]), "exhausted",
                                  min(_cooldown.values(), default=None))

    def start(self, system: str, question: str, tools: list[str]):
        if isinstance(self.backends[0], AnthropicApi):
            return ApiSession(self.backends[0], system, question, tools)
        return CliSession(self, system, question, tools)


class Scripted:
    """Replays fixed steps; for tests."""

    def __init__(self, steps: list[Step], single: dict | None = None):
        self.steps, self.single = list(steps), single

    def start(self, system: str, question: str, tools: list[str]):
        steps = list(self.steps)

        class _S:
            def step(self, results=None, note=None):
                return steps.pop(0) if steps else Step(error="script exhausted")
        return _S()

    def complete(self, system: str, prompt: str, schema: dict):
        return self.single or {}, Usage(), "scripted"
