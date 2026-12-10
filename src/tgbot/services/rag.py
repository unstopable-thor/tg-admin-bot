from __future__ import annotations

import asyncio
import hashlib
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any

from tgbot.config import Settings


class RagUnavailable(RuntimeError):
    pass


def chunk_text(text: str, size: int = 800, overlap: int = 100) -> list[str]:
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + size)
        if end < len(cleaned):
            cut = cleaned.rfind("\n", start, end)
            if cut > start + size // 2:
                end = cut
        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(cleaned):
            break
        start = max(end - overlap, start + 1)
    return chunks


class RagService:
    COLLECTION = "tgab_documents"
    VECTOR_SIZE = 384

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client: Any = None
        self._embedder: Any = None

    @property
    def enabled(self) -> bool:
        return bool(self.settings.rag_enabled)

    def _imports(self) -> tuple[Any, Any]:
        try:
            from fastembed import TextEmbedding
            from qdrant_client import QdrantClient
        except ImportError as exc:  # pragma: no cover - depends on optional extra
            raise RagUnavailable(
                "RAG-модуль не установлен. Установите extras: pip install -e '.[rag]'"
            ) from exc
        return TextEmbedding, QdrantClient

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        _, QdrantClient = self._imports()
        if self.settings.qdrant_url:
            self._client = QdrantClient(
                url=self.settings.qdrant_url,
                api_key=self.settings.qdrant_api_key or None,
            )
        else:
            path = self.settings.qdrant_local_path
            path.mkdir(parents=True, exist_ok=True)
            self._client = QdrantClient(path=str(path))
        return self._client

    def _get_embedder(self) -> Any:
        if self._embedder is not None:
            return self._embedder
        TextEmbedding, _ = self._imports()
        cache_dir = str(self.settings.embedding_cache_dir) if self.settings.embedding_cache_dir else None
        self._embedder = TextEmbedding(model_name=self.settings.embedding_model, cache_dir=cache_dir)
        return self._embedder

    def _ensure_collection(self) -> None:
        from qdrant_client import models as qm

        client = self._get_client()
        try:
            exists = client.collection_exists(self.COLLECTION)
        except Exception:
            exists = False
        if exists:
            return
        client.create_collection(
            collection_name=self.COLLECTION,
            vectors_config=qm.VectorParams(size=self.VECTOR_SIZE, distance=qm.Distance.COSINE),
        )

    async def index_document(
        self,
        *,
        chat_id: int,
        document_id: int,
        title: str,
        text: str,
        source_type: str = "text",
    ) -> int:
        if not self.enabled:
            raise RagUnavailable("RAG disabled")
        chunks = chunk_text(text)
        if not chunks:
            return 0
        embedder = self._get_embedder()
        vectors = await asyncio.to_thread(lambda: list(embedder.embed(chunks)))
        if not vectors:
            return 0
        self.VECTOR_SIZE = len(vectors[0])
        await asyncio.to_thread(self._ensure_collection)
        from qdrant_client import models as qm

        points = []
        for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=False)):
            point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{chat_id}:{document_id}:{index}"))
            points.append(
                qm.PointStruct(
                    id=point_id,
                    vector=list(map(float, vector)),
                    payload={
                        "chat_id": int(chat_id),
                        "document_id": int(document_id),
                        "title": title,
                        "source_type": source_type,
                        "chunk_index": index,
                        "text": chunk,
                    },
                )
            )
        client = self._get_client()
        await asyncio.to_thread(client.upsert, collection_name=self.COLLECTION, points=points)
        return len(points)

    async def search(self, chat_id: int, query: str, limit: int | None = None) -> list[dict[str, Any]]:
        if not self.enabled or not (query or "").strip():
            return []
        if not self._collection_ready():
            return []
        embedder = self._get_embedder()
        vector = await asyncio.to_thread(lambda: list(embedder.embed([query]))[0])
        from qdrant_client import models as qm

        client = self._get_client()
        response = await asyncio.to_thread(
            client.query_points,
            collection_name=self.COLLECTION,
            query=list(map(float, vector)),
            limit=limit or self.settings.rag_top_k,
            query_filter=qm.Filter(
                must=[qm.FieldCondition(key="chat_id", match=qm.MatchValue(value=int(chat_id)))]
            ),
            with_payload=True,
        )
        return [
            {
                "text": point.payload.get("text", ""),
                "title": point.payload.get("title", ""),
                "document_id": point.payload.get("document_id"),
                "score": point.score,
            }
            for point in response.points
        ]

    def _collection_ready(self) -> bool:
        if self._client is None:
            try:
                self._get_client()
            except RagUnavailable:
                return False
        try:
            return bool(self._client.collection_exists(self.COLLECTION))
        except Exception:
            return False

    async def delete_document(self, chat_id: int, document_id: int) -> None:
        if not self.enabled:
            return
        from qdrant_client import models as qm

        client = self._get_client()
        await asyncio.to_thread(
            client.delete,
            collection_name=self.COLLECTION,
            points_selector=qm.FilterSelector(
                filter=qm.Filter(
                    must=[
                        qm.FieldCondition(key="chat_id", match=qm.MatchValue(value=int(chat_id))),
                        qm.FieldCondition(key="document_id", match=qm.MatchValue(value=int(document_id))),
                    ]
                )
            ),
        )


@lru_cache
def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def extract_text(filename: str, data: bytes) -> str:
    suffix = Path(filename or "").suffix.lower()
    if suffix in {".txt", ".md", ".markdown", ".csv", ".json"}:
        return data.decode("utf-8", errors="replace")
    if suffix == ".pdf":
        import io

        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if suffix in {".docx", ".doc"}:
        import io

        from docx import Document

        document = Document(io.BytesIO(data))
        return "\n".join(paragraph.text for paragraph in document.paragraphs)
    return data.decode("utf-8", errors="replace")
