"""Export a run's trace as OpenTelemetry spans (GenAI semantic conventions), e.g. to Langfuse.

Every run already writes a complete JSON trace; this turns it into one root span per question with a child span per
model step and per tool call (tokens, cost, latency, SQL, errors). Off unless configured:

    OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=https://cloud.langfuse.com/api/public/otel/v1/traces
    OTEL_EXPORTER_OTLP_TRACES_HEADERS=Authorization=Basic <base64 of public_key:secret_key>

Any OTLP backend works (Langfuse, Arize Phoenix, Jaeger, Honeycomb). Needs the `otel` extra.
"""
from __future__ import annotations

import json
import os
import time

_provider = None


def enabled() -> bool:
    return bool(os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"))


def _tracer():
    global _provider
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    if _provider is None:
        _provider = TracerProvider(resource=Resource.create({"service.name": "ask-ebi"}))
        _provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))  # endpoint + headers from OTEL_* env
    return _provider.get_tracer("askebi")


def export(trace_doc: dict) -> None:
    """Emit spans for one finished run. Timestamps are reconstructed from the recorded latencies."""
    if not enabled():
        return
    tr = _tracer()
    end_ns = time.time_ns()
    start_ns = end_ns - int(trace_doc["totals"]["latency_ms"] * 1e6)
    cfg = trace_doc["config"]
    with tr.start_as_current_span("ask_ebi.question", start_time=start_ns, end_on_exit=False) as root:
        root.set_attribute("input.value", trace_doc["question"])
        root.set_attribute("output.value", json.dumps(trace_doc["answer"]))
        root.set_attribute("askebi.config", cfg["name"])
        root.set_attribute("askebi.status", trace_doc["answer"]["status"])
        root.set_attribute("askebi.grounded", bool(trace_doc["validation"]["grounded"]))
        root.set_attribute("gen_ai.request.model", cfg["model"])
        t = start_ns
        for s in trace_doc["steps"]:
            u = s["usage"]
            dur = int(u["latency_ms"] * 1e6)
            span = tr.start_span(f"model.step.{s['n']}", start_time=t)
            span.set_attribute("gen_ai.operation.name", "chat")
            span.set_attribute("gen_ai.system", "anthropic")
            span.set_attribute("gen_ai.request.model", cfg["model"])
            span.set_attribute("gen_ai.usage.input_tokens", u["input_tokens"])
            span.set_attribute("gen_ai.usage.output_tokens", u["output_tokens"])
            span.set_attribute("askebi.cost_usd_list_price", u["cost_usd"])
            span.set_attribute("askebi.provider", s["provider"])
            if s.get("final"):
                span.set_attribute("output.value", json.dumps(s["final"]))
            span.end(end_time=t + dur)
            t += dur
            for tc in s["tool_calls"]:
                d = int(tc["elapsed_ms"] * 1e6)
                ts = tr.start_span(f"tool.{tc['name']}", start_time=t)
                ts.set_attribute("gen_ai.operation.name", "execute_tool")
                ts.set_attribute("gen_ai.tool.name", tc["name"])
                ts.set_attribute("input.value", json.dumps(tc["args"]))
                ts.set_attribute("output.value", tc["result"][:2000])
                if tc.get("error"):
                    ts.set_attribute("error.type", tc["error"][:200])
                ts.end(end_time=t + d)
                t += d
    root.end(end_time=end_ns)


def flush() -> None:
    if _provider is not None:
        _provider.force_flush()
