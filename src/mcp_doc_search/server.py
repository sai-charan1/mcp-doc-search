"""MCP server exposing three read-only tools over a folder of documents."""

from __future__ import annotations

import argparse
import sys

from mcp.server.mcpserver import MCPServer

from .index import DocumentError, DocumentIndex

INSTRUCTIONS = (
    "Search a local folder of documents. Call search_documents first, answer only from the "
    "returned passages, and cite each one as path#chunk. Use read_document when a passage is "
    "not enough. If nothing relevant is returned, say so instead of guessing."
)


def build_server(root: str, chunk_words: int = 120) -> MCPServer:
    index = DocumentIndex(root, chunk_words=chunk_words)
    server = MCPServer("doc-search", instructions=INSTRUCTIONS)

    @server.tool()
    def list_documents() -> dict:
        """List every document in the folder with its number of chunks."""
        return {"documents": index.documents(), "skipped": index.skipped}

    @server.tool()
    def search_documents(query: str, top_k: int = 5) -> dict:
        """Search the documents. Returns the best passages with a path, chunk number and score.

        Cite a passage as path#chunk. A score is only comparable within one query.
        """
        try:
            hits = index.search(query, top_k=top_k)
        except DocumentError as exc:
            return {"error": str(exc)}
        for hit in hits:
            hit["citation"] = f"{hit['path']}#{hit['chunk']}" + (f" (page {hit['page']})" if "page" in hit else "")
        return {"query": query, "results": hits}

    @server.tool()
    def read_document(path: str) -> dict:
        """Read one whole document by the path that list_documents or search_documents returned."""
        try:
            return {"path": path, "text": index.read(path)}
        except DocumentError as exc:
            return {"error": str(exc)}

    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mcp-doc-search", description="MCP server for a folder of documents.")
    parser.add_argument("--root", required=True, help="folder of .md, .txt, .rst and .pdf files")
    parser.add_argument("--chunk-words", type=int, default=120, help="target words per chunk (default 120)")
    args = parser.parse_args(argv)
    try:
        server = build_server(args.root, args.chunk_words)
    except DocumentError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    server.run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
