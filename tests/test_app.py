"""Lancer avec : python -m unittest discover tests   (sans appel à Groq)"""
import unittest
from types import SimpleNamespace as NS

from starlette.testclient import TestClient

from backend import app as web
from backend import pages


class FakeEngine:
    failure = None

    def retrieve(self, question):
        metadata = {"page_label": "93", "original_text": "1.3 – CARBONE ÉQUIVALENT"}
        return [NS(node=NS(metadata=metadata), score=4.656)]

    def stream_answer(self, question, nodes):
        yield "CE = C + "
        if self.failure:
            raise self.failure
        yield "Mn/6"


class ApiTest(unittest.TestCase):
    def setUp(self):
        web.holder.engine, web.holder.status = FakeEngine(), "ready"
        self.client = TestClient(web.app)

    def ask(self, question="CE ?"):
        return self.client.post("/api/chat", json={"question": question})

    def test_events_arrive_in_order(self):
        events = [l[7:] for l in self.ask().text.splitlines() if l.startswith("event: ")]
        self.assertEqual(
            events, ["status", "sources", "status", "token", "token", "done"]
        )

    def test_failure_is_reported_without_details(self):
        web.holder.engine.failure = ValueError("secret")
        with self.assertLogs("rag", "ERROR"):
            body = self.ask().text
        self.assertIn("event: error", body)
        self.assertNotIn("secret", body)
        self.assertNotIn("event: done", body)

    def test_invalid_questions(self):
        self.assertEqual(self.ask("  ").status_code, 400)
        self.assertEqual(self.ask("a" * 1001).status_code, 400)
        self.assertEqual(self.client.post("/api/chat", content="{}").status_code, 415)

    def test_engine_still_loading(self):
        web.holder.engine = None
        self.assertEqual(self.ask().status_code, 503)

    def test_unknown_page(self):
        self.assertEqual(self.client.get("/api/pages/96.png").status_code, 404)


class HighlightTest(unittest.TestCase):
    def test_passage_position_on_rotated_page(self):
        boxes = pages.locate(93, "1.3 – CARBONE ÉQUIVALENT")
        self.assertTrue(boxes)
        for x0, y0, x1, y1 in boxes:
            # Colonne de gauche, vers le milieu de la page.
            self.assertTrue(0.02 < x0 < x1 < 0.26 and 0.36 < y0 < y1 < 0.44, (x0, y0, x1, y1))


if __name__ == "__main__":
    unittest.main()
