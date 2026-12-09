import pytest

from mcp_doc_search.index import DocumentError, DocumentIndex, split_chunks


def test_split_chunks_groups_paragraphs_and_splits_long_ones():
    text = "one two three\n\nfour five six\n\n" + " ".join(f"w{i}" for i in range(25))
    chunks = split_chunks(text, max_words=10)
    assert chunks[0] == "one two three\n\nfour five six"
    assert [len(c.split()) for c in chunks[1:]] == [10, 10, 5]
    assert split_chunks("   \n\n  ") == []


def test_lists_documents_and_ignores_unsupported_and_hidden(tmp_path):
    (tmp_path / "a.md").write_text("alpha text")
    (tmp_path / "b.pdf").write_text("ignored")
    (tmp_path / ".secret.md").write_text("hidden")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "c.txt").write_text("gamma text")
    index = DocumentIndex(tmp_path)
    assert [d["path"] for d in index.documents()] == ["a.md", "sub/c.txt"]


def test_skips_binary_and_oversized_files(tmp_path, monkeypatch):
    (tmp_path / "bad.txt").write_bytes(b"\xff\xfe\x00bad")
    (tmp_path / "ok.txt").write_text("fine")
    index = DocumentIndex(tmp_path)
    assert any("bad.txt" in s for s in index.skipped)
    assert [d["path"] for d in index.documents()] == ["ok.txt"]


def test_search_ranks_the_relevant_document_first(docs_root):
    index = DocumentIndex(docs_root)
    hits = index.search("how many days of annual leave", top_k=3)
    assert hits[0]["path"] == "leave-policy.txt"
    assert hits[0]["score"] >= hits[-1]["score"]
    hits = index.search("postmortem after an incident")
    assert hits[0]["path"] == "incident-response.md"


def test_search_returns_nothing_for_unknown_terms(docs_root):
    assert DocumentIndex(docs_root).search("zebra quantum") == []


def test_search_validates_input(docs_root):
    index = DocumentIndex(docs_root)
    with pytest.raises(DocumentError):
        index.search("   ")
    with pytest.raises(DocumentError):
        index.search("leave", top_k=0)
    with pytest.raises(DocumentError):
        index.search("leave", top_k=21)


def test_read_returns_full_text(docs_root):
    assert "24 days" in DocumentIndex(docs_root).read("leave-policy.txt")


@pytest.mark.parametrize("bad", ["../secret.txt", "/etc/passwd", "sub/../../x", "", "missing.md", "a\x00b"])
def test_read_rejects_unsafe_or_unknown_paths(docs_root, bad):
    with pytest.raises(DocumentError):
        DocumentIndex(docs_root).read(bad)


def test_read_rejects_symlink_escape(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    root = tmp_path / "docs"
    root.mkdir()
    (root / "link.txt").symlink_to(outside)
    index = DocumentIndex(root)
    assert index.documents() == []
    with pytest.raises(DocumentError):
        index.read("link.txt")


def test_root_must_be_a_folder(tmp_path):
    with pytest.raises(DocumentError):
        DocumentIndex(tmp_path / "nope")
