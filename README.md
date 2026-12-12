# mcp-doc-search

An MCP server that lets an AI assistant search and read a local folder of documents, and cite where each answer came from.

Point it at a folder of `.md`, `.txt`, `.rst` and `.pdf` files. The assistant gets three read-only tools. Search returns ranked passages with a `path#chunk` citation, so answers can be checked against the source.

## Tools

| Tool | What it does |
|---|---|
| `list_documents` | Lists every document with its chunk count, and any file it skipped and why |
| `search_documents(query, top_k=5)` | BM25 search. Returns passages with path, chunk number, score and a ready-made citation |
| `read_document(path)` | Returns one whole document |

Errors such as an empty query or a bad path come back as `{"error": "..."}` so the assistant can recover instead of the call failing.

## Install

```bash
pip install -e ".[pdf]"     # PDF support (pypdf)
pip install -e ".[dev]"     # tests
```

Python 3.10 or newer. It uses the MCP Python SDK 2.x.

## Run

```bash
mcp-doc-search --root ./examples/docs
```

The server speaks MCP over stdio. To use it from an MCP client, add an entry like this to the client's server config and point `--root` at your own folder:

```json
{
  "mcpServers": {
    "doc-search": {
      "command": "mcp-doc-search",
      "args": ["--root", "/absolute/path/to/your/docs"]
    }
  }
}
```

I have tested it over stdio with the MCP Python client (see `tests/test_server.py`). I have not tested it inside a specific desktop app, so check the client's own config format.

## How search works

Files are split into chunks of about 120 words along paragraph boundaries. Chunks are scored with BM25 (k1 = 1.5, b = 0.75) over lowercase alphanumeric tokens. There is no embedding model and no network call, so results are fast and repeatable. The trade-off is that it matches words, not meaning: "holiday" will not find "annual leave".

PDFs are read page by page, so each result carries a `page` number and the citation includes it. Scanned PDFs without a text layer return no text and are not OCR'd.

The index refreshes itself when files are added, removed or changed (checked by path, size and modified time on every tool call). No restart needed. Use `--chunk-words N` to change the chunk size.

## Safety

* Read-only. Nothing is written.
* `read_document` only serves files the index already knows, so `../` paths, absolute paths and null bytes are rejected.
* Symlinks and hidden files or folders are ignored, so a link cannot point outside the root.
* Text files over 1 MB (PDFs over 10 MB) and files that are not valid UTF-8 or readable PDFs are skipped and reported by `list_documents`.

## Layout

```
src/mcp_doc_search/
  index.py    loading, chunking, BM25, safe reads (no MCP imports)
  server.py   the three tools and the command line
tests/        index behavior, tool results, and a real stdio round trip
examples/docs sample documents
```

## Tests

```bash
pytest -q
```

Covered: chunking, ranking, input validation, path traversal and symlink escape, skipped files, tool output, and an end-to-end call through a stdio client.

## Limits

* Keyword search only. For meaning-based search, swap the `search` method for an embedding index.
* PDFs need the `pdf` extra, and scanned PDFs without a text layer are not OCR'd. Word files are not supported.
* Single folder, loaded into memory. Fine for thousands of short files, not for a large archive.

MIT license.
