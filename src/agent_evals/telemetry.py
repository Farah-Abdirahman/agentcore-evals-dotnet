"""Tracer setup: in-memory span recorder (CI, laptop) and a SigV4-signed OTLP exporter (CloudWatch)."""
from __future__ import annotations

import os
import threading
from collections import defaultdict
from dataclasses import dataclass
from enum import Enum

import requests
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.session import Session as BotoSession
from opentelemetry.exporter.otlp.proto.http import Compression
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Tracer

from . import genai


class SpanExport(str, Enum):
    NONE = "none"           # in memory only: on-demand evaluation and CI
    CLOUDWATCH = "cloudwatch"  # OTLP to the CloudWatch endpoint -> Transaction Search -> online evaluation
    OTLP = "otlp"           # standard OTEL_EXPORTER_OTLP_* settings, e.g. an ADOT collector


@dataclass(frozen=True)
class TelemetryOptions:
    service_name: str
    environment: str = "dev"
    export: SpanExport = SpanExport.NONE
    record_in_memory: bool = True
    region: str = os.environ.get("AWS_REGION", "us-east-1")
    log_group: str | None = None


def format_span(span: ReadableSpan) -> dict:
    """Turn a finished span into the JSON record that Transaction Search stores and Evaluate reads."""
    start, end = span.start_time, span.end_time
    record = {
        "resource": {"attributes": dict(span.resource.attributes)},
        "scope": {"name": span.instrumentation_scope.name, "version": span.instrumentation_scope.version or ""},
        "traceId": format(span.context.trace_id, "032x"),
        "spanId": format(span.context.span_id, "016x"),
        "flags": 256,
        "name": span.name,
        "kind": span.kind.name,
        "startTimeUnixNano": start,
        "endTimeUnixNano": end,
        "durationNano": end - start,
        "attributes": {k: (list(v) if isinstance(v, tuple) else v) for k, v in (span.attributes or {}).items()},
        "status": {"code": span.status.status_code.name},
    }
    if span.parent is not None:
        record["parentSpanId"] = format(span.parent.span_id, "016x")
    return record


class SessionSpanRecorder(SpanProcessor):
    """Keeps finished spans in memory, grouped by session.id, in the shape AgentCore Evaluations expects.

    Lets you call the Evaluate API right after a conversation instead of waiting minutes for ingestion.
    """

    def __init__(self) -> None:
        self._by_session: dict[str, list[dict]] = defaultdict(list)
        self._lock = threading.Lock()

    def on_end(self, span: ReadableSpan) -> None:
        session_id = (span.attributes or {}).get(genai.SESSION_ID)
        if session_id is None:
            return
        with self._lock:
            self._by_session[session_id].append(format_span(span))

    def get_session_spans(self, session_id: str) -> list[dict]:
        with self._lock:
            return sorted(self._by_session.get(session_id, []), key=lambda s: s["startTimeUnixNano"])

    def forget(self, session_id: str) -> None:
        with self._lock:
            self._by_session.pop(session_id, None)


class _SigV4Auth(requests.auth.AuthBase):
    """Signs each OTLP request with the default AWS credential chain (service 'xray')."""

    def __init__(self, region: str) -> None:
        self._region = region
        self._creds = BotoSession().get_credentials()

    def __call__(self, r: requests.PreparedRequest) -> requests.PreparedRequest:
        aws = AWSRequest(method=r.method, url=r.url, data=r.body, headers={"Content-Type": r.headers["Content-Type"]})
        SigV4Auth(self._creds.get_frozen_credentials(), "xray", self._region).add_auth(aws)
        for key, value in aws.headers.items():
            r.headers[key] = value
        return r


def _cloudwatch_exporter(region: str) -> OTLPSpanExporter:
    session = requests.Session()
    session.auth = _SigV4Auth(region)
    return OTLPSpanExporter(
        endpoint=f"https://xray.{region}.amazonaws.com/v1/traces",
        session=session,
        compression=Compression.NoCompression,  # we sign the body as sent
    )


class AgentTelemetry:
    """A tracer provider plus, optionally, an in-memory recorder."""

    def __init__(self, options: TelemetryOptions) -> None:
        self.options = options
        attributes = {
            "service.name": options.service_name,
            "deployment.environment.name": options.environment,
            genai.RESOURCE_SERVICE_TYPE: genai.SERVICE_TYPE_AGENT,
        }
        if options.log_group:
            attributes["aws.log.group.names"] = options.log_group
        self.provider = TracerProvider(resource=Resource.create(attributes))

        self.recorder: SessionSpanRecorder | None = None
        if options.record_in_memory:
            self.recorder = SessionSpanRecorder()
            self.provider.add_span_processor(self.recorder)

        if options.export is SpanExport.CLOUDWATCH:
            self.provider.add_span_processor(BatchSpanProcessor(_cloudwatch_exporter(options.region)))
        elif options.export is SpanExport.OTLP:
            self.provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))

    @property
    def tracer(self) -> Tracer:
        return self.provider.get_tracer(genai.SCOPE_NAME, genai.SCOPE_VERSION)

    def close(self) -> None:
        self.provider.force_flush()
        self.provider.shutdown()

    def __enter__(self) -> "AgentTelemetry":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
