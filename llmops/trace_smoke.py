"""Real MLflow server trace round-trip using the backend's export code."""
import os
os.environ["DOCWIZARD_TRACE"] = "true"
os.environ["MLFLOW_ENABLE_ASYNC_TRACE_LOGGING"] = "false"
from src import tracing
from mlflow import MlflowClient

root = tracing.root("CI RAG trace", streaming=True)
with tracing.activate(root):
    with tracing.span("document retrieval", "RETRIEVER") as retrieval:
        retrieval.outputs["sources"] = [{"chunk_id": "ci-source"}]
        with tracing.span("query embedding", "EMBEDDING"):
            pass
    with tracing.span("answer generation", "LLM") as generation:
        tracing.model(generation, "ci-local-model")
        generation.usage(10, 4)
root.finish()
trace_id = tracing.export_trace(root)
client = MlflowClient(tracking_uri="http://mlflow:5000")
trace = client.get_trace(trace_id)
assert trace is not None
assert len(trace.data.spans) == 4
spans = {s.name: s for s in trace.data.spans}
assert spans["query embedding"].parent_id == spans["document retrieval"].span_id
assert spans["answer generation"].get_attribute("mlflow.chat.tokenUsage")["total_tokens"] == 14
assert spans["document retrieval"].outputs["sources"][0]["chunk_id"] == "ci-source"
print("Native MLflow trace round-trip verified:", trace_id)
