"""Document loading, chunking and BM25 search. No dependency on MCP, so it is easy to test."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

try:  # optional: pip install "mcp-doc-search[pdf]"
    from pypdf import PdfReader
except ImportError:  # pragma: no cover
    PdfReader = None

TEXT_SUFFIXES = (".md", ".txt", ".rst")
SUPPORTED_SUFFIXES = TEXT_SUFFIXES + (".pdf",)
MAX_FILE_BYTES = 1_000_000
CHUNK_WORDS = 120
_TOKEN = re.compile(r"[a-z0-9]+")


class DocumentError(Exception):
    """A request the index cannot satisfy (unknown or unsafe path, empty query)."""


@dataclass(frozen=True)
class Chunk:
    path: str  # relative to the root, with forward slashes
    index: int  # position of the chunk inside its document
    text: str
    page: int | None = None  # 1-based page for PDFs


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def split_chunks(text: str, max_words: int = CHUNK_WORDS) -> list[str]:
    """Group paragraphs into chunks of roughly max_words. A long paragraph is split on words."""
    chunks: list[str] = []
    current: list[str] = []
    count = 0

    def flush() -> None:
        nonlocal current, count
        if current:
            chunks.append("\n\n".join(current).strip())
            current, count = [], 0

    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        words = paragraph.split()
        if len(words) > max_words:
            flush()
            for start in range(0, len(words), max_words):
                chunks.append(" ".join(words[start : start + max_words]))
            continue
        if count + len(words) > max_words:
            flush()
        current.append(paragraph)
        count += len(words)
    flush()
    return chunks


class DocumentIndex:
    """BM25 index over the chunks of every supported file under a folder."""

    def __init__(self, root: str | Path, k1: float = 1.5, b: float = 0.75, chunk_words: int = CHUNK_WORDS) -> None:
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise DocumentError(f"not a folder: {root}")
        if chunk_words < 20:
            raise DocumentError("chunk_words must be at least 20")
        self.k1, self.b, self.chunk_words = k1, b, chunk_words
        self._fingerprint: tuple = ()
        self.refresh(force=True)

    def _files(self) -> list[Path]:
        out = []
        for path in sorted(self.root.rglob("*")):
            rel = path.relative_to(self.root)
            if any(part.startswith(".") for part in rel.parts) or path.is_symlink() or not path.is_file():
                continue
            if path.suffix.lower() in SUPPORTED_SUFFIXES:
                out.append(path)
        return out

    def refresh(self, force: bool = False) -> bool:
        """Rebuild the index if files were added, removed or changed. Returns True if it rebuilt."""
        files = self._files()
        fingerprint = tuple((f.relative_to(self.root).as_posix(), f.stat().st_mtime_ns, f.stat().st_size) for f in files)
        if not force and fingerprint == self._fingerprint:
            return False
        self._fingerprint = fingerprint
        self.chunks, self.skipped = [], []
        self._term_freqs, self._doc_freq, self._lengths = [], Counter(), []
        self._load()
        return True

    def _read_pdf(self, path: Path) -> list[tuple[int, str]]:
        if PdfReader is None:
            raise DocumentError("PDF support needs: pip install 'mcp-doc-search[pdf]'")
        reader = PdfReader(str(path))
        return [(n, (page.extract_text() or "")) for n, page in enumerate(reader.pages, start=1)]

    def _load(self) -> None:
        for path in sorted(self.root.rglob("*")):
            rel = path.relative_to(self.root)
            if any(part.startswith(".") for part in rel.parts) or not path.is_file():
                continue
            if path.suffix.lower() not in SUPPORTED_SUFFIXES or path.is_symlink():
                continue
            if path.stat().st_size > MAX_FILE_BYTES * (10 if path.suffix.lower() == ".pdf" else 1):
                self.skipped.append(f"{rel.as_posix()} (larger than the size limit)")
                continue
            if path.suffix.lower() == ".pdf":
                try:
                    pages = self._read_pdf(path)
                except Exception as exc:  # unreadable, encrypted or PDF support missing
                    self.skipped.append(f"{rel.as_posix()} (PDF not readable: {exc})")
                    continue
                i = 0
                for page_no, page_text in pages:
                    for chunk_text in split_chunks(page_text, self.chunk_words):
                        self.chunks.append(Chunk(rel.as_posix(), i, chunk_text, page=page_no))
                        i += 1
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                self.skipped.append(f"{rel.as_posix()} (not valid UTF-8)")
                continue
            for i, chunk_text in enumerate(split_chunks(text, self.chunk_words)):
                self.chunks.append(Chunk(rel.as_posix(), i, chunk_text))
        for chunk in self.chunks:
            terms = tokenize(chunk.text)
            counts = Counter(terms)
            self._term_freqs.append(counts)
            self._lengths.append(len(terms))
            self._doc_freq.update(counts.keys())
        self._avg_len = (sum(self._lengths) / len(self._lengths)) if self._lengths else 0.0

    def documents(self) -> list[dict]:
        self.refresh()
        seen: dict[str, int] = {}
        for chunk in self.chunks:
            seen[chunk.path] = seen.get(chunk.path, 0) + 1
        return [{"path": p, "chunks": n} for p, n in seen.items()]

    def _idf(self, term: str) -> float:
        n, df = len(self.chunks), self._doc_freq.get(term, 0)
        return math.log(1 + (n - df + 0.5) / (df + 0.5))

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        if not query.strip():
            raise DocumentError("query is empty")
        self.refresh()
        if not 1 <= top_k <= 20:
            raise DocumentError("top_k must be between 1 and 20")
        terms = list(dict.fromkeys(tokenize(query)))
        scored = []
        for i, counts in enumerate(self._term_freqs):
            score = 0.0
            for term in terms:
                tf = counts.get(term, 0)
                if tf == 0:
                    continue
                norm = tf + self.k1 * (1 - self.b + self.b * self._lengths[i] / self._avg_len)
                score += self._idf(term) * tf * (self.k1 + 1) / norm
            if score > 0:
                scored.append((score, i))
        scored.sort(key=lambda item: (-item[0], item[1]))
        results = []
        for score, i in scored[:top_k]:
            c = self.chunks[i]
            hit = {"path": c.path, "chunk": c.index, "score": round(score, 4), "text": c.text}
            if c.page is not None:
                hit["page"] = c.page
            results.append(hit)
        return results

    def read(self, relative_path: str) -> str:
        """Return a whole document. Rejects anything outside the root or of an unsupported type."""
        self.refresh()
        if not relative_path or "\x00" in relative_path:
            raise DocumentError("path is empty or invalid")
        target = (self.root / relative_path).resolve()
        if self.root != target and self.root not in target.parents:
            raise DocumentError("path is outside the document folder")
        rel = target.relative_to(self.root)
        known = {c.path for c in self.chunks}
        if rel.as_posix() not in known:
            raise DocumentError(f"unknown document: {relative_path}")
        if target.suffix.lower() == ".pdf":
            return "\n\n".join(f"[page {n}]\n{t}" for n, t in self._read_pdf(target))
        return target.read_text(encoding="utf-8")
