import json
import pytest
from ingest import ingest


def test_chunk_size():
    chunks = ingest.chunk_text("A short sentence. " + "word " * 80, max_chunk_size=60)
    assert chunks and all(len(x) <= 60 for x in chunks)


def test_long_word():
    assert len(ingest.chunk_text("x" * 120, max_chunk_size=30)) == 4


def test_empty_text():
    assert ingest.chunk_text("  \n  ") == []


def test_page_overlap():
    chunks = ingest.page_chunks("one two three four five " * 150)
    assert len(chunks) > 1
    assert all(len(c) <= 1000 for c in chunks)
    assert chunks[1].split()[0] in chunks[0].split()


def record(name):
    return {"chunk_id": name, "document_id": "doc", "title": "Doc", "page": 1,
            "year": None, "url": None, "sha256": "a" * 64, "text": name}


class FakeClient:
    def __init__(self, host=None):
        self.calls = []
    def embed(self, model, input, truncate=False):
        self.calls.append(input)
        return {"embeddings": [[len(text), 1.0] for text in input]}


def test_indexer_writes_matching_chunks_and_vectors(tmp_path, monkeypatch):
    pdf_path = tmp_path / "test.pdf"
    pdf_path.write_bytes(b"placeholder")
    monkeypatch.setattr(ingest, "extract_chunks", lambda _: [record("first"), record("second")])
    monkeypatch.setattr(ingest, "KNOWLEDGE_BASE_DIR", tmp_path)
    monkeypatch.setattr(ingest.ollama, "Client", FakeClient)
    assert ingest.build_index([pdf_path]) == 2
    data = json.loads((tmp_path / ingest.INDEX_NAME).read_text())
    assert data["embeddings"] == [[5, 1.0], [6, 1.0]]
    assert data["chunks"] == [record("first"), record("second")]
    assert data["kind"] == "custom"
    assert ingest.build_index([pdf_path], append=True) == 2


def test_failed_embedding_preserves_index(tmp_path):
    path = tmp_path / ingest.INDEX_NAME
    path.write_text("previous")
    class Broken:
        def embed(self, **kwargs):
            raise RuntimeError("unavailable")
    with pytest.raises(RuntimeError):
        ingest.write_index(tmp_path, [record("first")], model="test", corpus_id="test", kind="nist", client=Broken())
    assert path.read_text() == "previous"


def test_real_pdf_corpus():
    from pathlib import Path
    from ingest.download_documents import check_document
    corpus = Path(ingest.__file__).parent / "corpus"
    manifest = json.loads((corpus / "manifest.json").read_text())
    assert len(manifest) == 5
    for doc in manifest:
        path = corpus / doc["file"]
        check_document(path, doc)
        chunks = ingest.extract_chunks(path, doc)
        assert chunks
        assert all(c["document_id"] == doc["id"] and 1 <= c["page"] <= doc["pages"] and len(c["text"]) <= 1000 for c in chunks)
        assert len({c["chunk_id"] for c in chunks}) == len(chunks)
