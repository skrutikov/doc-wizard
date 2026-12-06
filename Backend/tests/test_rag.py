import pickle
import pytest
import torch
from src import rag

class FakeOllama:
    def embed(self, model, input):
        return {"embeddings": [[1.0, 0.0]]}

def test_similarity_threshold(monkeypatch):
    monkeypatch.setattr(rag, "ollama_client", FakeOllama())
    result = rag.retrieve_chunks(["User: test"], ["relevant", "irrelevant"], torch.tensor([[1.0,0.0],[0.0,1.0]]), top_k=2, min_similarity=0.2)
    assert result == ["relevant"]

def test_index_mismatch(tmp_path, monkeypatch):
    text_path, emb_path = tmp_path / "vault.txt", tmp_path / "embeddings.emb"
    text_path.write_text("one\ntwo\n", encoding="utf-8")
    with emb_path.open("wb") as f:
        pickle.dump([[1.0, 0.0]], f)
    monkeypatch.setattr(rag, "KNOWLEDGE_BASE_FILE_PATH", text_path)
    monkeypatch.setattr(rag, "KNOWLEDGE_BASE_EMBEDDINGS_FILE_PATH", emb_path)
    rag.load_index.cache_clear()
    with pytest.raises(ValueError, match="out of sync"):
        rag.load_index()
    rag.load_index.cache_clear()
