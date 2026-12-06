from ingest.bootstrap_index import bootstrap_index, is_lfs_pointer


class FakeClient:
    def __init__(self):
        self.calls = []

    def embed(self, model, input):
        self.calls.append((model, input))
        return {"embeddings": [[float(len(input)), 1.0]]}


def test_prefers_bundled_embeddings_if_lfs_is_present(tmp_path):
    bundled = tmp_path / "seed"
    bundled.mkdir()
    (bundled / "vault.txt").write_text("line one\nline two\n")
    (bundled / "embeddings.emb").write_bytes(b"trusted-pickle-placeholder")
    client = FakeClient()
    target = tmp_path / "knowledge"
    assert bootstrap_index(target, bundled, client) == "bundled"
    assert client.calls == []
    assert bootstrap_index(target, bundled, client) == "existing"


def test_generates_without_git_lfs(tmp_path):
    bundled = tmp_path / "seed"
    bundled.mkdir()
    (bundled / "vault.txt").write_text("first\nsecond\n")
    (bundled / "embeddings.emb").write_text("version https://git-lfs.github.com/spec/v1\n")
    assert is_lfs_pointer(bundled / "embeddings.emb")
    target = tmp_path / "knowledge"
    client = FakeClient()
    assert bootstrap_index(target, bundled, client) == "generated"
    assert len(client.calls) == 2
    assert (target / "vault.txt").read_text() == "first\nsecond\n"
    assert bootstrap_index(target, bundled, client) == "existing"


def test_recreates_pointer_vectors_without_overwriting_existing_text(tmp_path):
    bundled = tmp_path / "seed"
    bundled.mkdir()
    (bundled / "vault.txt").write_text("bundled\n")
    target = tmp_path / "knowledge"
    target.mkdir()
    (target / "vault.txt").write_text("my custom material\n")
    (target / "embeddings.emb").write_text("version https://git-lfs.github.com/spec/v1\n")
    client = FakeClient()
    assert bootstrap_index(target, bundled, client) == "generated"
    assert client.calls[0][1] == "my custom material"
