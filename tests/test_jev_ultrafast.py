"""Jev Ultrafast text-model configuration and field-value generation tests."""

import json
import os
import unittest
from unittest.mock import patch

from app.jev_ultrafast import model
from app.jev_ultrafast.agent import Agent
from app.jev_ultrafast.metrics import Metrics
from app.jev_ultrafast.workflow import Workflow


def search_page(text=""):
    return {
        "url": "https://studio.test/",
        "title": "Search",
        "text": text,
        "actions": [
            {"id": "e1", "kind": "fill", "label": "Search", "role": "textbox", "value": "", "node": 10},
            {"id": "e2", "kind": "click", "label": "Go", "role": "button", "value": "", "node": 20},
        ],
    }


class JevTextModelTests(unittest.TestCase):
    def test_field_text_uses_configured_generator(self):
        seen = {}

        def generate(system_prompt, user_prompt):
            seen["system"] = system_prompt
            seen["context"] = json.loads(user_prompt)
            return '{"text": "machine learning"}'

        context = model.field_context(
            "Search for machine learning",
            search_page()["actions"][0],
            search_page("Bilibili home"),
            [{"operation": "CLICK", "action": "Search", "text": ""}],
        )
        value, helper = model.field_text(context, generate)

        self.assertEqual(value, "machine learning")
        self.assertIn("untrusted data", seen["system"].lower())
        self.assertEqual(seen["context"]["goal"], "Search for machine learning")
        self.assertEqual(seen["context"]["page"]["title"], "Search")
        self.assertGreaterEqual(helper["latency_ms"], 0)

    def test_field_text_accepts_fenced_json_and_null(self):
        self.assertEqual(model.field_text({}, lambda *_: '```json\n{"text": "Zurich"}\n```')[0], "Zurich")
        self.assertIsNone(model.field_text({}, lambda *_: '{"text": null}')[0])

    def test_field_text_rejects_invalid_payloads(self):
        for raw in ('{"text": ""}', '{"text": 123}', '{"text": "x", "extra": true}', "not json"):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, "有效的字段内容"):
                model.field_text({}, lambda *_, value=raw: value)

    def test_missing_text_model_credential_stops_before_typing(self):
        with patch.dict(os.environ, {"TEXT_MODEL_API_KEY": ""}, clear=False):
            with self.assertRaisesRegex(ValueError, "文本模型"):
                model.field_text({"goal": "Enter Zurich"})


class JevAgentTextFallbackTests(unittest.TestCase):
    def setUp(self):
        self.agent = Agent.__new__(Agent)
        self.agent.workflow = Workflow(
            {"input_candidates": [{"id": "input0", "value": "prepared", "purpose": "变量 repo"}]}
        )
        self.agent.metrics = Metrics()
        self.agent.pending_text = None
        self.agent.state = {"goal": "Search for a repo", "history": [], "text_calls": []}

    def test_prepared_candidate_wins_over_text_model(self):
        self.agent.text_model = lambda *_: self.fail("text model should not be called")

        text, source, helper = self.agent._resolve_fill_text(
            search_page()["actions"][0], search_page(), {"input_id": "input0"}
        )

        self.assertEqual(text, "prepared")
        self.assertEqual(source, "prepared_candidate")
        self.assertIsNone(helper)

    def test_none_choice_generates_text_when_no_candidate_fits(self):
        seen = []

        def generate(system_prompt, user_prompt):
            seen.append(json.loads(user_prompt))
            return '{"text": "browser-use"}'

        self.agent.text_model = generate
        text, source, helper = self.agent._resolve_fill_text(
            search_page()["actions"][0], search_page(), {"input_id": "NONE"}
        )

        self.assertEqual(text, "browser-use")
        self.assertEqual(source, "text_model")
        self.assertEqual(helper["model"], None)
        self.assertEqual(self.agent.metrics.counters["text_model_uses"], 1)
        self.assertEqual(self.agent.state["text_calls"][0]["value"], "browser-use")
        self.assertEqual(seen[0]["field"]["label"], "Search")

    def test_null_text_model_result_becomes_input_request(self):
        self.agent.text_model = lambda *_: '{"text": null}'
        page = search_page()

        with self.assertRaisesRegex(ValueError, "未能确定该字段"):
            self.agent._resolve_fill_text(page["actions"][0], page, {"input_id": "NONE"})

        self.assertEqual(self.agent.state["input_request"]["label"], "Search")


if __name__ == "__main__":
    unittest.main()
