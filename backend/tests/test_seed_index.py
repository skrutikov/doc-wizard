import pytest
from seed_index import seed_knowledge_base


def test_seed_only_when_empty(tmp_path):
    bundled = tmp_path / "bundled"
    bundled.mkdir()
    (bundled / "vault.txt").write_text("demo\n")
    (bundled / "embeddings.emb").write_bytes(b"trusted-demo-bytes")
    destination = tmp_path / "volume"
    assert seed_knowledge_base(destination, bundled)
    assert (destination / "vault.txt").read_text() == "demo\n"
    assert not seed_knowledge_base(destination, bundled)
    assert (destination / "embeddings.emb").read_bytes() == b"trusted-demo-bytes"


def test_partial_volume_is_not_overwritten(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (target / "vault.txt").write_text("custom data")
    with pytest.raises(RuntimeError, match="incomplete"):
        seed_knowledge_base(target, source)


def test_lfs_pointer_is_rejected(tmp_path):
    bundled = tmp_path / "bundled"
    bundled.mkdir()
    (bundled / "vault.txt").write_text("demo")
    (bundled / "embeddings.emb").write_bytes(b"version https://git-lfs.github.com/spec/v1\n")
    with pytest.raises(RuntimeError, match="Git LFS"):
        seed_knowledge_base(tmp_path / "volume", bundled)
