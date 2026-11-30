"""Qdrant Vector Database Integration via REST API."""

import logging
import uuid
from typing import Any, Dict, List, Optional

import httpx

from app.config import get_settings
from app.infrastructure.vector_store.base import (
    VectorStoreInterface,
    validate_chunk_ownership,
    validate_search_filters,
)
logger = logging.getLogger(__name__)


def _to_point_id(chunk_id: str) -> str:
    """Ensure point ID is a valid UUID string for Qdrant compatibility."""
    try:
        # Check if already a valid UUID
        return str(uuid.UUID(chunk_id))
    except (ValueError, AttributeError):
        # Generate deterministic UUIDv5 from chunk_id string
        return str(uuid.uuid5(uuid.NAMESPACE_DNS, str(chunk_id)))


class QdrantVectorStore(VectorStoreInterface):
    """Production vector database interface connecting to Qdrant via HTTP REST API."""

    def __init__(
        self,
        url: Optional[str] = None,
        api_key: Optional[str] = None,
        collection_name: Optional[str] = None,
        vector_size: Optional[int] = None,
    ):
        settings = get_settings()
        self.url = (url or settings.qdrant_url).rstrip("/")
        self.api_key = api_key or settings.qdrant_api_key
        self.collection_name = collection_name or settings.qdrant_collection
        self.vector_size = vector_size or settings.embedding_dimension

        self.headers = {"Content-Type": "application/json"}
        if self.api_key:
            self.headers["api-key"] = self.api_key

        self._ensure_collection()

    @property
    def collection(self) -> Optional[str]:
        """Expose collection identifier cleanly for ownership deletion capability checks."""
        return getattr(self, "collection_name", None)

    @staticmethod
    def _build_must_filter(filters: Dict[str, Any]) -> Dict[str, Any]:
        """Construct mandatory Qdrant ownership filter clauses."""
        must_clauses: List[Dict[str, Any]] = [
            {"key": "user_id", "match": {"value": str(filters["user_id"])}},
            {"key": "workspace_id", "match": {"value": str(filters["workspace_id"])}},
            {"key": "document_id", "match": {"value": str(filters["document_id"])}},
        ]
        if filters.get("is_table") is not None:
            must_clauses.append({
                "key": "is_table",
                "match": {"value": bool(filters["is_table"])},
            })
        return {"must": must_clauses}

    @staticmethod
    def _payload_matches_filters(
        payload: Dict[str, Any],
        filters: Dict[str, Any],
    ) -> bool:
        """Defense-in-depth verification ensuring returned payload strictly matches filters."""
        return all(
            payload.get(key) == value
            for key, value in filters.items()
            if value is not None
        )

    @staticmethod
    def _build_chunk_metadata(payload: Dict[str, Any]) -> Dict[str, Any]:
        """Build standardized metadata dictionary preserving ownership fields."""
        return {
            "user_id": payload.get("user_id"),
            "workspace_id": payload.get("workspace_id"),
            "document_id": payload.get("document_id"),
            "filename": payload.get("filename"),
            "page_number": payload.get("page_number"),
            "page_chunk_index": payload.get("page_chunk_index"),
            "section": payload.get("section"),
            "is_table": payload.get("is_table"),
        }

    def _ensure_payload_indexes(self, client: httpx.Client) -> None:
        """Best-effort payload index creation for fast filtered Qdrant queries."""
        index_fields = {
            "user_id": "keyword",
            "workspace_id": "keyword",
            "document_id": "keyword",
            "is_table": "bool",
        }
        for field_name, field_schema in index_fields.items():
            try:
                client.put(
                    f"{self.url}/collections/{self.collection_name}/index",
                    headers=self.headers,
                    json={"field_name": field_name, "field_schema": field_schema},
                )
            except Exception:
                pass

    def _ensure_collection(self) -> bool:
        """Create Qdrant collection with Cosine distance if it does not already exist."""
        try:
            with httpx.Client(timeout=10.0) as client:
                res = client.get(f"{self.url}/collections/{self.collection_name}", headers=self.headers)
                if res.status_code == 200:
                    return True

                # Create collection
                payload = {
                    "vectors": {
                        "size": self.vector_size,
                        "distance": "Cosine",
                    }
                }
                put_res = client.put(
                    f"{self.url}/collections/{self.collection_name}",
                    headers=self.headers,
                    json=payload,
                )
                if put_res.status_code in (200, 201):
                    logger.info("Created Qdrant collection: %s", self.collection_name)
                    self._ensure_payload_indexes(client)
                    return True
                logger.warning("Failed to create Qdrant collection: %s %s", put_res.status_code, put_res.text)
                return False
        except Exception as e:
            logger.debug("Could not reach Qdrant server at %s: %s", self.url, e)
            return False

    def is_healthy(self) -> bool:
        """Check if Qdrant endpoint is reachable and responsive."""
        try:
            with httpx.Client(timeout=5.0) as client:
                res = client.get(f"{self.url}/healthz", headers=self.headers)
                return res.status_code == 200
        except Exception:
            return False

    def upsert_chunks(
        self,
        chunks: List[Dict[str, Any]],
        embeddings: List[List[float]],
    ) -> int:
        validate_chunk_ownership(chunks)
        if len(chunks) != len(embeddings):
            raise ValueError("Each chunk must correspond to exactly one embedding vector.")
        if not chunks:
            return 0

        points = []
        for chunk, emb in zip(chunks, embeddings):
            p_id = _to_point_id(str(chunk["chunk_id"]))
            points.append({
                "id": p_id,
                "vector": emb,
                "payload": {
                    "chunk_id": str(chunk["chunk_id"]),
                    "document_id": str(chunk["document_id"]),
                    "user_id": chunk["user_id"],
                    "workspace_id": chunk["workspace_id"],
                    "filename": str(chunk.get("filename", "")),
                    "page_number": int(chunk.get("page_number", 1)),
                    "page_chunk_index": int(chunk.get("page_chunk_index", 1)),
                    "section": chunk.get("section") or "",
                    "is_table": bool(chunk.get("is_table", False)),
                    "text": chunk.get("text", ""),
                },
            })

        batch_size = 250
        with httpx.Client(timeout=30.0) as client:
            for start in range(0, len(points), batch_size):
                batch = points[start : start + batch_size]
                res = client.put(
                    f"{self.url}/collections/{self.collection_name}/points?wait=true",
                    headers=self.headers,
                    json={"points": batch},
                )
                if res.status_code not in (200, 201):
                    raise RuntimeError(f"Qdrant upsert failed ({res.status_code}): {res.text}")

        return len(points)

    def search_chunks(
        self,
        query_embedding: List[float],
        top_k: int = 5,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Perform ownership-isolated semantic similarity search against Qdrant."""
        validated = validate_search_filters(filters)
        if top_k <= 0:
            return []

        query_payload: Dict[str, Any] = {
            "vector": query_embedding,
            "limit": top_k,
            "filter": self._build_must_filter(validated),
            "with_payload": True,
        }

        with httpx.Client(timeout=10.0) as client:
            res = client.post(
                f"{self.url}/collections/{self.collection_name}/points/search",
                headers=self.headers,
                json=query_payload,
            )
            if res.status_code != 200:
                raise RuntimeError(f"Qdrant search error ({res.status_code}): {res.text}")

            hits = res.json().get("result", [])
            matches: List[Dict[str, Any]] = []
            for hit in hits:
                payload = hit.get("payload") or {}
                if not self._payload_matches_filters(payload, validated):
                    continue

                score = float(hit.get("score", 0.0))
                distance = max(0.0, min(1.0, round(1.0 - score, 4)))
                matches.append({
                    "chunk_id": payload.get("chunk_id", str(hit.get("id"))),
                    "text": payload.get("text", ""),
                    "metadata": self._build_chunk_metadata(payload),
                    "distance": distance,
                    "score": round(score, 4),
                })
            return matches

    def count_chunks(self) -> int:
        try:
            with httpx.Client(timeout=5.0) as client:
                res = client.post(
                    f"{self.url}/collections/{self.collection_name}/points/count",
                    headers=self.headers,
                    json={"exact": True},
                )
                if res.status_code == 200:
                    return res.json().get("result", {}).get("count", 0)
        except Exception:
            pass
        return 0

    def get_chunks_by_document(
        self,
        document_id: str,
        *,
        user_id: str,
        workspace_id: str,
    ) -> List[Dict[str, Any]]:
        """Retrieve all owned chunks for a document via Qdrant scroll API."""
        validated = validate_search_filters({
            "document_id": document_id,
            "user_id": user_id,
            "workspace_id": workspace_id,
        })

        chunks: List[Dict[str, Any]] = []
        offset = None
        filter_payload = self._build_must_filter(validated)

        with httpx.Client(timeout=15.0) as client:
            while True:
                body: Dict[str, Any] = {
                    "filter": filter_payload,
                    "limit": 100,
                    "with_payload": True,
                    "with_vector": False,
                }
                if offset is not None:
                    body["offset"] = offset

                res = client.post(
                    f"{self.url}/collections/{self.collection_name}/points/scroll",
                    headers=self.headers,
                    json=body,
                )
                if res.status_code != 200:
                    raise RuntimeError(f"Qdrant scroll error ({res.status_code}): {res.text}")

                data = res.json().get("result", {})
                points = data.get("points", [])
                for p in points:
                    payload = p.get("payload") or {}
                    if not self._payload_matches_filters(payload, validated):
                        continue

                    chunks.append({
                        "chunk_id": payload.get("chunk_id", str(p.get("id"))),
                        "document_id": payload.get("document_id"),
                        "text": payload.get("text", ""),
                        "page_number": payload.get("page_number", 1),
                        "page_chunk_index": payload.get("page_chunk_index", 1),
                        "section": payload.get("section", ""),
                        "is_table": payload.get("is_table", False),
                        "filename": payload.get("filename", ""),
                        "metadata": self._build_chunk_metadata(payload),
                    })

                offset = data.get("next_page_offset")
                if not offset:
                    break

        chunks.sort(
            key=lambda item: (
                item.get("page_number", 1),
                item.get("page_chunk_index", 1),
            )
        )
        return chunks

    def delete_owned_chunks(
        self,
        document_id: str,
        *,
        user_id: str,
        workspace_id: str,
    ) -> bool:
        """Delete all Qdrant points scoped to an owned document, user, and workspace."""
        validated = validate_search_filters({
            "document_id": document_id,
            "user_id": user_id,
            "workspace_id": workspace_id,
        })

        filter_payload = self._build_must_filter(validated)
        try:
            with httpx.Client(timeout=15.0) as client:
                res = client.post(
                    f"{self.url}/collections/{self.collection_name}/points/delete?wait=true",
                    headers=self.headers,
                    json={"filter": filter_payload},
                )
                if res.status_code not in (200, 202):
                    logger.warning(
                        "Qdrant delete_owned_chunks failed (%s): %s",
                        res.status_code,
                        res.text,
                    )
                    return False

            remaining = self.get_chunks_by_document(
                document_id,
                user_id=user_id,
                workspace_id=workspace_id,
            )
            return not remaining
        except Exception as exc:
            logger.warning(
                "Qdrant delete_owned_chunks failed for %s: %s",
                document_id,
                exc,
            )
            return False
