"""Opt-in local tracing. No MLflow import or network access on the RAG path.

A request owns a small span tree. Only completed trees enter a bounded queue;
one daemon exporter performs SDK calls and drops failed exports. No raw text
is retained unless explicitly enabled. Never use tracing as an audit log.
"""
import logging
import os
import queue
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

logger = logging.getLogger("uvicorn.error.docwizard.tracing")
ENABLED = os.getenv("DOCWIZARD_TRACE", "false").lower() == "true"
CONTENT = os.getenv("DOCWIZARD_TRACE_CONTENT", "false").lower() == "true"
EXPERIMENT = "DocWizard RAG"
MAX_TEXT = 16000
MAX_SPANS = 32
_pending = queue.Queue(maxsize=32)
_lock = threading.Lock()
_worker = None
_active = ContextVar("docwizard_trace_span", default=None)


def text(value):
    """Call only for explicitly optional content fields."""
    if CONTENT and isinstance(value, str):
        return value[:MAX_TEXT]
    return None


def field_value(obj, key):
    return obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)


@dataclass
class Span:
    name: str
    kind: str
    inputs: dict = field(default_factory=dict)
    outputs: dict = field(default_factory=dict)
    attributes: dict = field(default_factory=dict)
    children: list = field(default_factory=list)
    started: int = field(default_factory=time.time_ns)
    ended: int = 0
    status: str = "OK"
    count: int = 1

    def usage(self, incoming, outgoing=None):
        # Do not invent missing token counts (including incomplete generations).
        if type(incoming) is int and incoming >= 0:
            tokens = {"input_tokens": incoming}
            if type(outgoing) is int and outgoing >= 0:
                tokens.update(output_tokens=outgoing, total_tokens=incoming + outgoing)
            self.attributes["mlflow.chat.tokenUsage"] = tokens

    def ollama_usage(self, response):
        self.usage(field_value(response, "prompt_eval_count"), field_value(response, "eval_count"))

    def finish(self, error=None):
        if self.ended:
            return
        self.ended = time.time_ns()
        if error is not None:
            self.status = "ERROR"
            # Never include exception messages or stack traces, which may contain text.
            self.attributes["error.type"] = type(error).__name__


class NullSpan:
    def __init__(self):
        self.inputs = {}
        self.outputs = {}
        self.attributes = {}

    def usage(self, *args):
        pass

    def ollama_usage(self, *args):
        pass

    def finish(self, *args):
        pass


@contextmanager
def activate(span):
    token = _active.set(span if isinstance(span, Span) else None)
    try:
        yield
    finally:
        _active.reset(token)


def root(name, **inputs):
    return Span(name, "CHAIN", inputs=inputs) if ENABLED else NullSpan()


def child(name, kind, **inputs):
    parent = _active.get()
    if parent is None or len(parent.children) >= MAX_SPANS:
        return NullSpan()
    span = Span(name, kind, inputs=inputs)
    parent.children.append(span)
    return span


@contextmanager
def span(name, kind, **inputs):
    record = child(name, kind, **inputs)
    with activate(record):
        try:
            yield record
        except BaseException as exc:
            record.finish(exc)
            raise
        finally:
            record.finish()


def model(record, tag):
    record.attributes["mlflow.llm.model"] = tag
    record.attributes["mlflow.llm.provider"] = "ollama"


def source_summary(sources):
    return [{k: s[k] for k in ("citation", "chunk_id", "page", "score", "retrieval_role", "retrieval_round")
             if k in s} for s in sources]


def complete(record, error=None):
    if not isinstance(record, Span):
        return
    record.finish(error)
    try:
        global _worker
        with _lock:
            if _worker is None or not _worker.is_alive():
                _worker = threading.Thread(target=_export_loop, daemon=True, name="docwizard-trace-export")
                _worker.start()
        _pending.put_nowait(record)
    except queue.Full:
        logger.warning("MLflow trace queue full; dropping trace")
    except Exception as exc:
        logger.warning("MLflow trace enqueue failed: %s", type(exc).__name__)


def _export_loop():
    while True:
        record = _pending.get()
        try:
            export_trace(record)
        except Exception as exc:
            logger.warning("MLflow trace export failed: %s", type(exc).__name__)
        finally:
            _pending.task_done()


def export_trace(record):
    """Called only by the exporter, or an explicit integration test."""
    os.environ.setdefault("MLFLOW_ENABLE_TELEMETRY", "false")
    os.environ.setdefault("MLFLOW_ENABLE_ASYNC_TRACE_LOGGING", "false")
    os.environ.setdefault("MLFLOW_HTTP_REQUEST_TIMEOUT", "3")
    os.environ.setdefault("MLFLOW_HTTP_REQUEST_MAX_RETRIES", "0")
    import mlflow
    from mlflow import MlflowClient

    # Fixed local Compose address by default; optional explicit deployment setting.
    uri = os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
    mlflow.set_tracking_uri(uri)
    client = MlflowClient(tracking_uri=uri)
    experiment = client.get_experiment_by_name(EXPERIMENT)
    experiment_id = experiment.experiment_id if experiment else client.create_experiment(EXPERIMENT)

    def send(node, parent=None):
        live = mlflow.start_span_no_context(
            node.name, span_type=node.kind, parent_span=parent,
            inputs=node.inputs, attributes=node.attributes,
            # Only the root assigns the experiment. Children inherit it from
            # their parent; MLflow 3.18.1's detached-span provider otherwise
            # accesses a nonexistent _span attribute on its OTel span.
            experiment_id=experiment_id if parent is None else None,
            start_time_ns=node.started,
            tags={"docwizard.source": "live-rag", "docwizard.content": str(CONTENT).lower()}
            if parent is None else None,
        )
        try:
            for c in node.children:
                send(c, live)
        finally:
            live.end(outputs=node.outputs, status=node.status, end_time_ns=node.ended or node.started)
        return live.trace_id

    return send(record)
