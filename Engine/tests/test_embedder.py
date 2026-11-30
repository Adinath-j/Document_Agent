"""Test suite for Embeddings Engine (OpenAI and SentenceTransformers providers)."""

import math
import unittest
from unittest.mock import MagicMock, patch

import importlib.util

from app.infrastructure.document_processing.embedder import (
    GeminiEmbeddingProvider,
    HashingEmbeddingProvider,
    OpenAIEmbeddingProvider,
    SentenceTransformerEmbeddingProvider,
    generate_embeddings,
    get_embedding_dimension,
    get_embedding_provider,
)


class TestEmbeddingEngine(unittest.TestCase):
    """Unit tests for embedding generation across local and cloud providers."""

    @unittest.skipUnless(
        importlib.util.find_spec("sentence_transformers") is not None,
        "sentence-transformers (optional neural embedder) is not installed; offline hashing provider is covered instead.",
    )
    def test_sentence_transformer_provider_dimension_and_encoding(self):
        local_provider = SentenceTransformerEmbeddingProvider()
        self.assertEqual(local_provider.get_dimension(), 384)

        texts = [
            "Infosys reported steady revenue growth in digital transformation services.",
            "Operating cash flow reached record highs in fiscal year 2026.",
        ]
        embeddings = local_provider.generate_embeddings(texts)
        self.assertEqual(len(embeddings), 2)
        self.assertEqual(len(embeddings[0]), 384)
        self.assertEqual(len(embeddings[1]), 384)

        # Verify unit normalization (L2 norm should be approximately 1.0)
        norm = math.sqrt(sum(x * x for x in embeddings[0]))
        self.assertAlmostEqual(norm, 1.0, places=4)

    def test_hashing_provider_is_deterministic_and_normalized(self):
        provider = HashingEmbeddingProvider()
        self.assertEqual(provider.get_dimension(), 384)
        embeddings = provider.generate_embeddings(["Revenue and net income grew", "Revenue and net income grew"])
        self.assertEqual(len(embeddings[0]), 384)
        self.assertEqual(embeddings[0], embeddings[1])
        norm = math.sqrt(sum(x * x for x in embeddings[0]))
        self.assertAlmostEqual(norm, 1.0, places=4)

    def test_empty_input_returns_empty_list(self):
        local_provider = HashingEmbeddingProvider()
        embeddings = local_provider.generate_embeddings([])
        self.assertEqual(embeddings, [])

    def test_openai_embedding_provider_requires_key(self):
        with self.assertRaises(ValueError):
            OpenAIEmbeddingProvider(api_key="")

    @patch("httpx.Client.post")
    def test_openai_embedding_provider_mock_response(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "data": [
                {"embedding": [0.05] * 1536, "index": 0},
                {"embedding": [0.10] * 1536, "index": 1},
            ]
        }
        mock_post.return_value = mock_resp

        openai_prov = OpenAIEmbeddingProvider(api_key="test-sk-key-12345")
        self.assertEqual(openai_prov.get_dimension(), 1536)

        results = openai_prov.generate_embeddings(["Sample chunk 1", "Sample chunk 2"])
        self.assertEqual(len(results), 2)
        self.assertEqual(len(results[0]), 1536)

    @patch("httpx.Client.post")
    def test_gemini_embedding_provider_and_key_isolation(self, mock_post):
        from types import SimpleNamespace
        import app.infrastructure.document_processing.embedder as emb_mod

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "embeddings": [
                {"values": [1.0] + [0.0] * 1535},
                {"values": [0.0, 1.0] + [0.0] * 1534},
            ]
        }
        mock_post.return_value = mock_resp

        gem_prov = GeminiEmbeddingProvider(api_key="test-gem-key", dimension=1536)
        vecs = gem_prov.generate_embeddings(["Revenue row", "Profit row"])
        self.assertEqual(len(vecs), 2)
        self.assertEqual(len(vecs[0]), 1536)
        _, kwargs = mock_post.call_args
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], "test-gem-key")
        self.assertEqual(kwargs["json"]["requests"][0]["outputDimensionality"], 1536)

        orig_singleton = emb_mod._active_embedding_provider
        try:
            # Verify a Gemini LLM_API_KEY never leaks into OpenAI embeddings
            emb_mod._active_embedding_provider = None
            mixed_settings = SimpleNamespace(
                embedding_provider="openai",
                embedding_model="text-embedding-3-small",
                embedding_dimension=1536,
                llm_provider="gemini",
                openai_api_key=None,
                gemini_api_key="gem-key-only",
                llm_api_key="gem-key-only",
            )
            with patch.object(emb_mod, "get_settings", return_value=mixed_settings):
                prov = get_embedding_provider()
                self.assertIsInstance(prov, HashingEmbeddingProvider)

            emb_mod._active_embedding_provider = None
            gem_settings = SimpleNamespace(
                embedding_provider="gemini",
                embedding_model="gemini-embedding-2",
                embedding_dimension=1536,
                llm_provider="gemini",
                openai_api_key=None,
                gemini_api_key="gem-key-only",
                llm_api_key=None,
            )
            with patch.object(emb_mod, "get_settings", return_value=gem_settings):
                prov2 = get_embedding_provider()
                self.assertIsInstance(prov2, GeminiEmbeddingProvider)
                self.assertEqual(prov2.model, "gemini-embedding-2")
        finally:
            emb_mod._active_embedding_provider = orig_singleton


if __name__ == "__main__":
    unittest.main()
