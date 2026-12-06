import pickle

from ingest import ingest


def test_chunk_size():
    chunks = ingest.chunk_text("A short sentence. " + "word " * 80, max_chunk_size=60)
    assert chunks and all(len(x) <= 60 for x in chunks)


def test_long_word():
    assert len(ingest.chunk_text("x" * 120, max_chunk_size=30)) == 4


def test_empty_text():
    assert ingest.chunk_text("  \n  ") == []


def test_indexer_writes_matching_chunks_and_vectors(tmp_path, monkeypatch):
    pdf_path = tmp_path / "test.pdf"
    pdf_path.write_bytes(b"placeholder")

    monkeypatch.setattr(ingest, "extract_chunks", lambda _: ["first chunk", "second chunk"])
    monkeypatch.setattr(ingest, "KNOWLEDGE_BASE_FILE_PATH", tmp_path / "vault.txt")
    monkeypatch.setattr(ingest, "KNOWLEDGE_BASE_EMBEDDINGS_FILE_PATH", tmp_path / "embeddings.emb")

    class FakeClient:
        def __init__(self, host):
            self.host = host

        def embed(self, model, input):
            return {"embeddings": [[len(input), 0.0]]}

    monkeypatch.setattr(ingest.ollama, "Client", FakeClient)
    assert ingest.build_index([pdf_path]) == 2
    assert (tmp_path / "vault.txt").read_text() == "first chunk\nsecond chunk\n"
    with (tmp_path / "embeddings.emb").open("rb") as f:
        vectors = pickle.load(f)
    assert vectors == [[11, 0.0], [12, 0.0]]
