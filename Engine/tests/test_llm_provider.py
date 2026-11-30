"""Unit tests for LLM Provider abstraction and StructuredOutputParser."""

import unittest
from pydantic import BaseModel
from app.infrastructure.llm import (
    LLMResponse,
    MockLLMProvider,
    StructuredOutputParser,
    get_llm_provider,
)


class SampleSchema(BaseModel):
    company_name: str
    fiscal_year: int


class TestLLMProvider(unittest.TestCase):
    """Test suite verifying LLM provider layer and response validation."""

    def test_mock_provider_generation(self):
        provider = MockLLMProvider()
        resp = provider.generate(prompt="extract financial statements from report")
        self.assertIsInstance(resp, LLMResponse)
        data = resp.json()
        self.assertIn("metrics", data)
        self.assertGreater(len(data["metrics"]), 0)

    def test_structured_output_parser_cleans_markdown(self):
        raw_markdown = '```json\n{"company_name": "Infosys", "fiscal_year": 2026}\n```'
        parsed = StructuredOutputParser.parse_and_validate(raw_markdown, SampleSchema)
        self.assertEqual(parsed.company_name, "Infosys")
        self.assertEqual(parsed.fiscal_year, 2026)

    def test_structured_output_parser_invalid_json(self):
        invalid_raw = '```json\n{"company_name": "Incomplete"\n```'
        with self.assertRaises(ValueError):
            StructuredOutputParser.parse_and_validate(invalid_raw, SampleSchema)

    def test_openai_provider_refusal_raises_error(self):
        from unittest.mock import MagicMock, patch
        from app.infrastructure.llm.provider import OpenAILLMProvider

        with patch("httpx.Client.post") as mock_post:
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {
                "choices": [{
                    "message": {
                        "content": None,
                        "refusal": "I cannot interpret this proprietary financial document."
                    }
                }]
            }
            mock_post.return_value = mock_resp

            provider = OpenAILLMProvider(api_key="test-key")
            with self.assertRaises(RuntimeError) as ctx:
                provider.generate("Analyze this document")
            self.assertIn("refused", str(ctx.exception).lower())

    def test_openai_provider_rate_limit_retry(self):
        from unittest.mock import MagicMock, patch
        from app.infrastructure.llm.provider import OpenAILLMProvider

        with patch("httpx.Client.post") as mock_post:
            mock_429 = MagicMock()
            mock_429.status_code = 429
            mock_429.text = "Rate limit reached"

            mock_200 = MagicMock()
            mock_200.status_code = 200
            mock_200.json.return_value = {
                "choices": [{"message": {"content": '{"metrics": []}'}}]
            }

            mock_post.side_effect = [mock_429, mock_200]

            provider = OpenAILLMProvider(api_key="test-key")
            resp = provider.generate("Analyze statement")
            self.assertEqual(resp.json(), {"metrics": []})

    def test_gemini_provider_omits_temperature_and_retries(self):
        from unittest.mock import MagicMock, patch
        from types import SimpleNamespace
        from app.infrastructure.llm.provider import GeminiLLMProvider

        with patch("httpx.Client.post") as mock_post:
            mock_429 = MagicMock()
            mock_429.status_code = 429
            mock_429.text = "Quota transient limit"

            mock_200 = MagicMock()
            mock_200.status_code = 200
            mock_200.json.return_value = {
                "candidates": [{"content": {"parts": [{"text": '{"status": "ok"}'}]}}]
            }

            mock_post.side_effect = [mock_429, mock_200]
            provider = GeminiLLMProvider(api_key="test-gem-key", model="gemini-3.8-flash")
            resp = provider.generate("Extract metrics", system_instruction="Return JSON")

            self.assertEqual(resp.json(), {"status": "ok"})
            _, kwargs = mock_post.call_args
            self.assertEqual(kwargs["headers"]["x-goog-api-key"], "test-gem-key")
            self.assertNotIn("temperature", kwargs["json"]["generationConfig"])

            fake_settings = SimpleNamespace(
                llm_provider="gemini",
                llm_model="gpt-6.1-sol",
                llm_reasoning_effort="high",
                openai_api_key=None,
                gemini_api_key="test-gem-key",
                llm_api_key=None,
                openai_base_url="https://api.openai.com/v1",
                app_env="development",
            )
            with patch("app.infrastructure.llm.provider.get_settings", return_value=fake_settings):
                resolved = get_llm_provider()
                self.assertIsInstance(resolved, GeminiLLMProvider)
                self.assertEqual(resolved.model, "gemini-3.8-flash")

    def test_research_llm_provider_isolated_from_processing_llm(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from app.infrastructure.llm.provider import (
            GeminiLLMProvider,
            MockLLMProvider,
            get_research_llm_provider,
        )

        split_settings = SimpleNamespace(
            llm_provider="mock",
            llm_model="gpt-4o",
            llm_reasoning_effort="high",
            openai_api_key=None,
            gemini_api_key="test-gem-key",
            llm_api_key=None,
            openai_base_url="https://api.openai.com/v1",
            app_env="development",
            research_llm_provider="gemini",
            research_llm_model="gemini-4-hydrogen",
        )
        with patch("app.infrastructure.llm.provider.get_settings", return_value=split_settings):
            self.assertIsInstance(get_llm_provider(), MockLLMProvider)
            chat_llm = get_research_llm_provider()
            self.assertIsInstance(chat_llm, GeminiLLMProvider)
            self.assertEqual(chat_llm.model, "gemini-4-hydrogen")


if __name__ == "__main__":
    unittest.main()

