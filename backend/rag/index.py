"""Document search by meaning (embeddings) and by keywords (SQLite FTS5), merged together."""
from __future__ import annotations

import asyncio
import math
import re
from array import array
from pathlib import Path

from errors import ApiError
from models.router import Router
from rag import extract
from rag.ocr import Ocr
from store import Store, new_id
from telemetry import now

CHUNK, OVERLAP = 900, 150


def split(text: str) -> list[str]:
    """Cut text into overlapping pieces, at a paragraph, line or sentence end when there is one."""
    text = re.sub(r"[ \t]+", " ", text).strip()
    pieces, start = [], 0
    while start < len(text):
        end = min(start + CHUNK, len(text))
        if end < len(text):
            for mark in ("\n\n", "\n", ". ", " "):
                cut = text.rfind(mark, start + CHUNK // 2, end)
                if cut > 0:
                    end = cut + len(mark)
                    break
        if piece := text[start:end].strip():
            pieces.append(piece)
        if end >= len(text):
            break
        start = max(end - OVERLAP, start + 1)
        while start < end and not text[start - 1].isspace():  # do not start mid-word
            start += 1
    return pieces


def pack(vector: list[float]) -> bytes:
    size = math.sqrt(sum(v * v for v in vector)) or 1.0
    return array("f", (v / size for v in vector)).tobytes()


def unpack(blob: bytes) -> array:
    vector = array("f")
    vector.frombytes(blob)
    return vector


class Index:
    def __init__(self, store: Store, router: Router, ocr: Ocr):
        self.store, self.router, self.ocr = store, router, ocr

    async def _embed(self, texts: list[str], purpose: str) -> list[bytes] | None:
        """None when no embedding model is available, so search carries on with keywords."""
        try:
            model = (await self.router.pick("embed")).model
            if "nomic" in model:  # this model expects to be told what the text is for
                texts = [f"search_{purpose}: {t}" for t in texts]
            vectors = []
            for i in range(0, len(texts), 16):
                vectors += await self.router.runtime.embed(model, texts[i : i + 16])
            return [pack(v) for v in vectors]
        except ApiError:
            return None

    async def add(self, filename: str, data: bytes) -> dict:
        filename = re.sub(r"[\x00-\x1f/\\]", "_", Path(filename.replace("\\", "/")).name)[:120] or "file"
        kind = extract.kind_of(filename)
        await asyncio.to_thread(extract.check_contents, kind, data, filename)
        document_id = new_id("doc")
        path = self.store.uploads / f"{document_id}{Path(filename).suffix.lower()}"  # never the user's own name
        path.write_bytes(data)
        try:
            pages, used_ocr = await asyncio.to_thread(extract.extract, path, kind, self.ocr)
            chunks = [(p.number, piece) for p in pages for piece in split(p.text)]
            if not chunks and kind != "image":
                raise ApiError(400, "IRIS found no readable text in this file.")
            vectors = await self._embed([t for _, t in chunks], "document") if chunks else None
            doc = {
                "document_id": document_id, "filename": filename, "kind": kind, "size_bytes": len(data),
                "pages": len(pages), "chunks": len(chunks), "used_ocr": used_ocr,
                "search": "hybrid" if vectors else "keyword", "created_at": now(), "path": str(path),
            }
            self.store.add_document(doc, [(p, t, vectors[i] if vectors else None) for i, (p, t) in enumerate(chunks)])
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return doc

    def get(self, document_id: str) -> dict:
        doc = self.store.one("SELECT * FROM documents WHERE document_id=?", (document_id,))
        if not doc:
            raise ApiError(404, "That document does not exist.")
        return doc

    def text(self, document_id: str) -> str:
        """The whole document, without the overlap between pieces."""
        out = ""
        for row in self.store.all("SELECT page, text FROM chunks WHERE document_id=? ORDER BY id", (document_id,)):
            piece = row["text"]
            for n in range(min(len(piece), len(out), OVERLAP + 20), 10, -1):
                if out.endswith(piece[:n]):
                    piece = piece[n:]
                    break
            else:
                piece = "\n" + piece if out else piece
            out += piece
        return out

    async def search(self, question: str, document_ids: list[str] | None = None, top_k: int = 4) -> list[dict]:
        where, args = "", []
        if document_ids is not None:
            for document_id in document_ids:
                self.get(document_id)
            where, args = f"WHERE c.document_id IN ({','.join('?' * len(document_ids))})", list(document_ids)
        rows = self.store.all(
            f"SELECT c.id,c.document_id,c.page,c.text,c.embedding,d.filename FROM chunks c JOIN documents d USING(document_id) {where}", args
        )
        if not rows:
            return []
        by_id = {r["id"]: r for r in rows}
        ranks: dict[int, float] = {}
        similarity: dict[int, float] = {}

        words = [w for w in re.findall(r"\w+", question) if len(w) > 1][:40]
        if words:
            match = " OR ".join(f'"{w}"' for w in words)
            hits = self.store.all("SELECT rowid AS id FROM chunk_words WHERE chunk_words MATCH ? ORDER BY rank LIMIT 500", (match,))
            for place, hit in enumerate([h for h in hits if h["id"] in by_id][:30]):
                ranks[hit["id"]] = 1 / (60 + place)

        if any(r["embedding"] for r in rows) and (vectors := await self._embed([question], "query")):
            query = unpack(vectors[0])
            for r in rows:
                if r["embedding"] and len(r["embedding"]) == len(vectors[0]):
                    similarity[r["id"]] = sum(a * b for a, b in zip(query, unpack(r["embedding"])))
            for place, chunk_id in enumerate(sorted(similarity, key=similarity.get, reverse=True)[:30]):
                ranks[chunk_id] = ranks.get(chunk_id, 0) + 1 / (60 + place)

        best = sorted(ranks, key=ranks.get, reverse=True)[:top_k]
        return [
            {
                "document_id": by_id[i]["document_id"], "filename": by_id[i]["filename"], "page": by_id[i]["page"],
                "snippet": by_id[i]["text"], "score": round(similarity.get(i, ranks[i] * 30), 3),
            }
            for i in best
        ]

