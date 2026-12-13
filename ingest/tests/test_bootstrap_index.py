import json
from ingest import bootstrap_index as boot
from ingest import ingest


class FakeClient:
    def __init__(self):
        self.calls = []
    def embed(self, model, input, truncate=False):
        self.calls.append(input)
        return {"embeddings": [[1.0, 0.0] for _ in input]}


def test_migration_and_idempotence(tmp_path, monkeypatch):
    bundled = tmp_path / "seed"
    bundled.mkdir()
    manifest = [{"id":"test","file":"test.pdf","sha256":"a"*64}]
    (bundled / "manifest.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(boot, "extract_chunks", lambda path, doc: [{"chunk_id":"test-1","text":"example"}])
    target = tmp_path / "knowledge"
    target.mkdir()
    (target / "vault.txt").write_text("legacy demo")
    (target / "embeddings.emb").write_bytes(b"legacy vectors")
    client = FakeClient()
    assert boot.bootstrap_index(target, bundled, client) == "generated"
    assert boot.bootstrap_index(target, bundled, client) == "existing"
    assert len(client.calls) == 1
    assert (target / "vault.txt").read_text() == "legacy demo"
    assert (target / "embeddings.emb").read_bytes() == b"legacy vectors"
    manifest[0]["sha256"] = "b"*64
    (bundled / "manifest.json").write_text(json.dumps(manifest))
    assert boot.bootstrap_index(target, bundled, client) == "generated"
    assert len(client.calls) == 2


def test_custom_index_preserved(tmp_path):
    bundled = tmp_path / "seed"
    bundled.mkdir()
    (bundled / "manifest.json").write_text("[]")
    target = tmp_path / "knowledge"
    target.mkdir()
    (target / ingest.INDEX_NAME).write_text(json.dumps({"kind":"custom","version":2,"embedding_model":"embeddinggemma"}))
    assert boot.bootstrap_index(target, bundled, FakeClient()) == "existing"
