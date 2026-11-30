"""Embedding Engine with Dual Provider Support: OpenAI and SentenceTransformers.

Supports:
- OpenAI text-embedding-3-small (1536-dimensional dense vectors) as primary provider
- SentenceTransformers all-MiniLM-L6-v2 (384-dimensional dense vectors) as local offline fallback
"""

import hashlib
import importlib.util
import logging
import math
import os
import re
import time
from abc import ABC, abstractmethod
from collections import Counter
from typing import List, Optional

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


class EmbeddingProviderInterface(ABC):
    """Abstract interface for dense vector embedding generation."""

    @abstractmethod
    def generate_embeddings(self, texts: List[str]) -> List[List[float]]:
        """Generate normalized dense vector embeddings for input text batch."""
        pass

    @abstractmethod
    def get_dimension(self) -> int:
        """Return the vector dimensionality of the embedding model."""
        pass

    @abstractmethod
    def get_model_name(self) -> str:
        """Return canonical name of the active model."""
        pass


class OpenAIEmbeddingProvider(EmbeddingProviderInterface):
    """Official OpenAI Embeddings API Provider (text-embedding-3-small, 1536-dim)."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "text-embedding-3-small",
        dimension: int = 1536,
        base_url: str = "https://api.openai.com/v1",
    ):
        settings = get_settings()
        if api_key is not None:
            self.api_key = api_key
        else:
            llm_prov = getattr(settings, "llm_provider", "openai").lower()
            self.api_key = settings.openai_api_key or (
                settings.llm_api_key if llm_prov == "openai" else None
            )
        if not self.api_key:
            raise ValueError(
                "OPENAI_API_KEY is required for OpenAI embedding generation. "
                "Provide OPENAI_API_KEY in .env or configure EMBEDDING_PROVIDER=sentence-transformers."
            )
        self.model = model
        self.dimension = dimension
        self.base_url = base_url.rstrip("/")

    def get_dimension(self) -> int:
        return self.dimension

    def get_model_name(self) -> str:
        return self.model

    def generate_embeddings(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []

        # Filter and sanitize whitespace
        clean_texts = [t.strip() if t.strip() else "[EMPTY]" for t in texts]
        results: List[List[float]] = []
        batch_size = 100

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        for i in range(0, len(clean_texts), batch_size):
            batch = clean_texts[i : i + batch_size]
            payload = {
                "input": batch,
                "model": self.model,
                "encoding_format": "float",
            }

            # Retry with exponential backoff for rate limits (429) or transient 5xx errors
            max_retries = 3
            backoff = 1.0
            success = False
            last_err = None

            for attempt in range(max_retries):
                try:
                    with httpx.Client(timeout=45.0) as client:
                        resp = client.post(
                            f"{self.base_url}/embeddings",
                            headers=headers,
                            json=payload,
                        )
                        if resp.status_code == 200:
                            data = resp.json()
                            batch_embeddings = [item["embedding"] for item in data["data"]]
                            results.extend(batch_embeddings)
                            success = True
                            break
                        elif resp.status_code == 429:
                            if "insufficient_quota" in resp.text or "credit_balance_exhausted" in resp.text:
                                raise RuntimeError(
                                    "OpenAI Embeddings credit quota exhausted (429 insufficient_quota). "
                                    "Zero-padded fallback vectors are strictly prohibited. "
                                    "Please check your OpenAI billing plan or configure EMBEDDING_PROVIDER=sentence-transformers."
                                )

                            time.sleep(backoff)
                            backoff *= 2.0
                            last_err = RuntimeError(f"OpenAI Embeddings rate limit (429): {resp.text}")
                        else:
                            raise RuntimeError(
                                f"OpenAI Embeddings API error ({resp.status_code}): {resp.text}"
                            )
                except httpx.RequestError as e:
                    last_err = e
                    time.sleep(backoff)
                    backoff *= 2.0

            if not success:
                raise RuntimeError(
                    f"Failed to generate OpenAI embeddings after {max_retries} attempts: {last_err}"
                )

        return results


class GeminiEmbeddingProvider(EmbeddingProviderInterface):
    """Google Gemini Embeddings REST API Provider (gemini-embedding-2, configurable dimension)."""

    DEFAULT_MODEL = "gemini-embedding-2"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = DEFAULT_MODEL,
        dimension: int = 1536,
    ):
        settings = get_settings()
        if api_key is not None:
            self.api_key = api_key
        else:
            llm_prov = getattr(settings, "llm_provider", "openai").lower()
            self.api_key = getattr(settings, "gemini_api_key", None) or (
                settings.llm_api_key if llm_prov == "gemini" else None
            )
        if not self.api_key:
            raise ValueError(
                "GEMINI_API_KEY is required for Gemini embedding generation. "
                "Provide GEMINI_API_KEY in .env or use EMBEDDING_PROVIDER=sentence-transformers / hashing."
            )
        self.model = model or self.DEFAULT_MODEL
        self.dimension = dimension

    def get_dimension(self) -> int:
        return self.dimension

    def get_model_name(self) -> str:
        return self.model

    @staticmethod
    def _normalize(vec: List[float]) -> List[float]:
        norm = math.sqrt(sum(float(v) * float(v) for v in vec))
        if norm > 0:
            return [float(v) / norm for v in vec]
        return [float(v) for v in vec]

    def generate_embeddings(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []

        clean_texts = [t.strip() if t.strip() else "[EMPTY]" for t in texts]
        results: List[List[float]] = []
        batch_size = 100
        endpoint = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:batchEmbedContents"
        )
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }

        for i in range(0, len(clean_texts), batch_size):
            batch = clean_texts[i : i + batch_size]
            payload = {
                "requests": [
                    {
                        "model": f"models/{self.model}",
                        "content": {"parts": [{"text": text}]},
                        "outputDimensionality": self.dimension,
                    }
                    for text in batch
                ]
            }

            max_retries = 3
            backoff = 1.0
            success = False
            last_err: Optional[Exception] = None

            for _ in range(max_retries):
                try:
                    with httpx.Client(timeout=45.0) as client:
                        resp = client.post(endpoint, headers=headers, json=payload)
                    if resp.status_code == 200:
                        data = resp.json()
                        items = data.get("embeddings") or []
                        if len(items) != len(batch):
                            raise RuntimeError(
                                f"Gemini batchEmbedContents count mismatch: expected {len(batch)}, got {len(items)}"
                            )
                        for item in items:
                            values = item.get("values") or []
                            if len(values) != self.dimension:
                                raise RuntimeError(
                                    f"Gemini embedding dimension mismatch: expected {self.dimension}, got {len(values)}"
                                )
                            results.append(self._normalize(values))
                        success = True
                        break
                    if resp.status_code in (429, 500, 502, 503, 504):
                        time.sleep(backoff)
                        backoff *= 2.0
                        last_err = RuntimeError(
                            f"Gemini Embeddings API transient error ({resp.status_code}): {resp.text}"
                        )
                        continue
                    raise RuntimeError(
                        f"Gemini Embeddings API error ({resp.status_code}): {resp.text}"
                    )
                except httpx.RequestError as exc:
                    last_err = exc
                    time.sleep(backoff)
                    backoff *= 2.0

            if not success:
                raise RuntimeError(
                    f"Failed to generate Gemini embeddings after {max_retries} attempts: {last_err}"
                )

        return results


class HashingEmbeddingProvider(EmbeddingProviderInterface):
    """Deterministic, dependency-free local embedding provider.

    Produces normalized 384-dimensional hashed bag-of-words vectors. It provides
    reproducible semantic retrieval for offline development, CI, and air-gapped
    installations where SentenceTransformers / PyTorch model weights are not
    available. It is a lexical hashing model, not a replacement for a trained
    neural embedder in production.
    """

    DIMENSION = 384

    def __init__(self, dimension: int = DIMENSION):
        self.dimension = dimension

    def get_dimension(self) -> int:
        return self.dimension

    def get_model_name(self) -> str:
        return "local-hashing-bow-v1"

    def generate_embeddings(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []

        results: List[List[float]] = []
        for text in texts:
            tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
            counts = Counter(tokens)
            vector = [0.0] * self.dimension
            for token, count in counts.items():
                digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
                index = int.from_bytes(digest[:4], "big") % self.dimension
                sign = 1.0 if digest[4] & 1 else -1.0
                vector[index] += sign * (1.0 + math.log(count))

            norm = math.sqrt(sum(v * v for v in vector))
            if norm > 0:
                vector = [v / norm for v in vector]
            results.append(vector)
        return results


class SentenceTransformerEmbeddingProvider(EmbeddingProviderInterface):
    """Local SentenceTransformers Provider (all-MiniLM-L6-v2, 384-dim)."""

    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2"):
        self.model_name = model_name
        self._model = None

    def _get_model(self):
        if self._model is None:
            # Safe offline operation when models are cached locally
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
            from sentence_transformers import SentenceTransformer
            logger.info("Loading SentenceTransformer model: %s", self.model_name)
            self._model = SentenceTransformer(self.model_name)
        return self._model

    def get_dimension(self) -> int:
        return 384

    def get_model_name(self) -> str:
        return self.model_name

    def generate_embeddings(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        clean_texts = [t.strip() if t.strip() else "[EMPTY]" for t in texts]
        model = self._get_model()
        embeddings = model.encode(
            clean_texts,
            batch_size=32,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        return embeddings.tolist()


_active_embedding_provider: Optional[EmbeddingProviderInterface] = None


def get_embedding_provider() -> EmbeddingProviderInterface:
    """Return the configured active embedding provider singleton."""
    global _active_embedding_provider
    if _active_embedding_provider is None:
        settings = get_settings()
        prov_type = getattr(settings, "embedding_provider", "openai").lower()
        llm_prov = getattr(settings, "llm_provider", "openai").lower()
        openai_key = getattr(settings, "openai_api_key", None) or (
            getattr(settings, "llm_api_key", None) if llm_prov == "openai" else None
        )
        gemini_key = getattr(settings, "gemini_api_key", None) or (
            getattr(settings, "llm_api_key", None) if llm_prov == "gemini" else None
        )
        emb_model = getattr(settings, "embedding_model", "")
        emb_dim = getattr(settings, "embedding_dimension", 1536)

        if (prov_type == "openai" or prov_type == "text-embedding-3-small") and openai_key:
            logger.info("Active Embedding Provider: OpenAI (text-embedding-3-small, 1536-dim)")
            _active_embedding_provider = OpenAIEmbeddingProvider(
                api_key=openai_key,
                model=emb_model or "text-embedding-3-small",
                dimension=emb_dim,
            )
        elif prov_type in ("gemini", "gemini-embedding-2", "gemini-embedding-001") and gemini_key:
            resolved_model = (
                emb_model if emb_model.lower().startswith("gemini") else GeminiEmbeddingProvider.DEFAULT_MODEL
            )
            logger.info("Active Embedding Provider: Gemini (%s, %d-dim)", resolved_model, emb_dim)
            _active_embedding_provider = GeminiEmbeddingProvider(
                api_key=gemini_key,
                model=resolved_model,
                dimension=emb_dim,
            )
        elif prov_type in ("hashing", "hash", "deterministic"):
            logger.info("Active Embedding Provider: local deterministic hashing (384-dim, offline)")
            _active_embedding_provider = HashingEmbeddingProvider()
        elif prov_type in ("sentence-transformers", "sentence_transformers", "local", "st"):
            if importlib.util.find_spec("sentence_transformers") is None:
                logger.warning(
                    "EMBEDDING_PROVIDER=%s requested but sentence-transformers is not installed. "
                    "Falling back to the dependency-free local hashing provider. Install "
                    "sentence-transformers for neural local embeddings.",
                    prov_type,
                )
                _active_embedding_provider = HashingEmbeddingProvider()
            else:
                logger.info(
                    "Active Embedding Provider: SentenceTransformers (all-MiniLM-L6-v2, 384-dim local)"
                )
                _active_embedding_provider = SentenceTransformerEmbeddingProvider(
                    model_name=getattr(
                        settings, "embedding_model_name", "sentence-transformers/all-MiniLM-L6-v2"
                    )
                )
        else:
            # Default offline path: OpenAI was requested without a key, or an
            # unknown provider name was supplied. Never require cloud credentials
            # for deterministic local operation.
            logger.info("Active Embedding Provider: local deterministic hashing (384-dim, offline)")
            _active_embedding_provider = HashingEmbeddingProvider()

    return _active_embedding_provider


def generate_embeddings(texts: List[str]) -> List[List[float]]:
    """Generate embeddings for text chunks using active provider."""
    return get_embedding_provider().generate_embeddings(texts)


def get_embedding_dimension() -> int:
    """Return active embedding dimension."""
    return get_embedding_provider().get_dimension()


def load_embedding_model():
    """Backward-compatible helper returning the active embedding model or provider."""
    provider = get_embedding_provider()
    if isinstance(provider, SentenceTransformerEmbeddingProvider):
        return provider._get_model()
    return provider

