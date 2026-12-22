import io
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tradelens import connectors as net
from tradelens.api import Task, create_app
from tradelens.intelligence import canonical, classify, evidence, summarize
from tradelens.service import Conflict, Lost, Store, run_one


class Rules(unittest.TestCase):
    def test_topic_alone_is_not_deployment(self):
        self.assertEqual(
            classify("Industry report on industrial robots", True), "unknown"
        )
        self.assertEqual(classify("尚未达成机器人采购协议", True), "unknown")
        self.assertEqual(
            classify("Kaufvertrag für Roboter nicht unterzeichnet", True), "unknown"
        )

    def test_negative(self):
        for s in [
            "We have not signed a purchase agreement for robots",
            "机器人采购协议已取消",
            "Expired RFQ for robots",
        ]:
            self.assertEqual(classify(s, True), "unknown")

    def test_url(self):
        self.assertEqual(
            canonical("https://TEST.org/x?utm_term=x&id=1#item"),
            "https://test.org/x?id=1",
        )
        for url in [
            "http://test.org",
            "https://test.com@evil.org",
            "https://127.0.0.1",
            "file:///tmp/x",
            "https://evil.org:8080/",
        ]:
            with self.assertRaises(ValueError):
                canonical(url)

    def test_rebind(self):
        with patch.object(
            net.socket,
            "getaddrinfo",
            return_value=[(0, 0, 0, 0, ("8.8.8.8", 443)), (0, 0, 0, 0, ("::1", 443))],
        ):
            with self.assertRaises(net.Rejected):
                net.public_ip("test.org")

    def test_page_guard(self):
        with patch.dict(os.environ, {"ALLOWED_HOSTS": "company.org"}):
            with self.assertRaises(net.Rejected):
                net.page_text("https://other.org", "机器人")

    def test_order_and_freshness(self):
        def item(d):
            return evidence(
                {
                    "date": d,
                    "url": "https://www.schaeffler.com/x",
                    "quote": "testing industrial robots",
                },
                "import",
                "工业机器人",
                date(2026, 12, 22),
            )

        a, b = item("2023-01"), item("2026-01")
        with self.assertRaises(ValueError):
            item("2029-01")
        for rows in [[a, b], [b, a]]:
            lead = summarize(rows, "德国", "工业机器人")[0]
            self.assertEqual(len(lead["evidence"]), 1)
            self.assertEqual(lead["grade"], "待核")
            self.assertEqual(lead["lead"]["date"], "2026-01")

    def test_model_grounding(self):
        good = {"eid": "aa", "quote": "testing robots", "question": "还有哪些试点？"}
        items = [good, dict(good, quote="confirmed RFQ"), dict(good, eid="bb")]
        with patch.object(net, "function", return_value={"items": items}):
            self.assertEqual(
                net.analyst(
                    "德国",
                    "工业机器人",
                    [{"eid": "aa", "quote": "We are testing robots"}],
                ),
                [good],
            )

    def test_function_contract(self):
        with (
            patch.dict(os.environ, {"LLM_API_KEY": "dummy"}),
            patch.object(net, "request_json") as req,
        ):

            def response(name):
                return {
                    "choices": [
                        {
                            "message": {
                                "tool_calls": [
                                    {
                                        "function": {
                                            "name": name,
                                            "arguments": json.dumps(
                                                {"queries": ["robot testing"]}
                                            ),
                                        }
                                    }
                                ]
                            }
                        }
                    ]
                }

            req.return_value = response("untrusted")
            with self.assertRaises(net.Rejected):
                net.plan("DE", "robot")
            req.return_value = response("plan_search")
            self.assertEqual(net.plan("DE", "robot"), ["robot testing"])


class Durable(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.s = Store(Path(d.name) / "db")
        self.spec = Task().spec()

    def test_idempotency_race(self):
        with ThreadPoolExecutor(16) as pool:
            ids = list(pool.map(lambda _: self.s.submit(self.spec, "same"), range(64)))
        self.assertEqual(len(set(ids)), 1)
        with self.assertRaises(Conflict):
            self.s.submit(dict(self.spec, ai=True), "same")

    def test_fencing_and_resume(self):
        jid = self.s.submit(self.spec, "a")
        _, gen, _ = self.s.claim()
        self.s.stage(jid, gen, "saved", lambda: 123)
        with self.s.db(True) as c:
            c.execute("UPDATE jobs SET lease=0")
        reopened = Store(self.s.path)
        _, new, _ = reopened.claim()
        self.assertEqual(reopened.stage(jid, new, "saved", lambda: 1 / 0), 123)
        with self.assertRaises(Lost):
            self.s.finish(jid, gen, "done")

    def test_cancel_fences_worker(self):
        jid = self.s.submit(self.spec, "a")
        self.s.claim()
        self.s.cancel(jid)
        with self.assertRaises(Lost):
            self.s.finish(jid, 1, "done")
        self.assertEqual(self.s.read(jid)["status"], "cancelled")

    def test_live_follow_up_and_retry(self):
        jid = self.s.submit(dict(self.spec, mode="live"), "a")
        item = {
            "url": "https://example.org/news",
            "quote": "testing robots in a factory",
        }
        with (
            patch.dict(os.environ, {"ALLOWED_HOSTS": ""}),
            patch.object(
                net,
                "discover",
                side_effect=[[item], net.Temporary("429"), [], [], [item]],
            ) as search,
        ):
            run_one(self.s)
            self.assertEqual(self.s.read(jid)["status"], "queued")
            with self.s.db(True) as c:
                c.execute("UPDATE jobs SET available=0")
            run_one(self.s)
            j = self.s.read(jid)
            self.assertEqual(j["unique"], 1)
            self.assertEqual(j["gen"], 2)
            self.assertEqual(search.call_count, 5)
            self.assertIn("site:example.org", j["queries"][-1])

    def test_degraded_model(self):
        jid = self.s.submit(dict(self.spec, ai=True), "a")
        with patch.object(net, "analyst", side_effect=net.Rejected("bad")):
            run_one(self.s)
        j = self.s.read(jid)
        self.assertEqual(j["status"], "done")
        self.assertTrue(j["warnings"])

    def test_invalid_row_isolated(self):
        rows = [
            {"url": "https://example.org/x", "quote": "robot pilot", "date": d}
            for d in ["", "2020-13"]
        ]
        jid = self.s.submit(dict(self.spec, mode="import", rows=rows), "a")
        run_one(self.s)
        self.assertEqual(self.s.read(jid)["invalid"], 1)


class Web(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.enterContext(
            patch.dict(os.environ, {"TL_API_KEY": "", "BRAVE_API_KEY": ""})
        )
        self.c = self.enterContext(TestClient(create_app(Path(d.name) / "db")))
        self.path = "/api/jobs/" + self.c.get("/api/jobs").json()[0]["id"]

    def test_replay(self):
        job = self.c.get(self.path).json()
        self.assertEqual(job["unique"], 8)
        self.assertEqual([r["score"] for r in job["leads"]], [100, 80, 78, 65, 65, 57])
        self.assertEqual(job["leads"][0]["lead"]["level"], "agreement")

    def test_export_injection_and_concurrency(self):
        l = self.c.get(self.path).json()["leads"][0]
        path = self.path + "/review/" + l["id"]
        payload = dict(
            rev=0, status="accepted", comment="=1+1</script><img onerror=evil()>"
        )
        self.assertEqual(self.c.post(path, json=payload).status_code, 200)
        self.assertEqual(self.c.post(path, json=payload).status_code, 409)
        x = load_workbook(io.BytesIO(self.c.get(self.path + "/export.xlsx").content))
        self.assertEqual(len(x.worksheets), 6)
        self.assertEqual(x.worksheets[0]["K3"].value, payload["comment"])
        self.assertFalse(
            any(cell.data_type == "f" for ws in x for row in ws for cell in row)
        )
        self.assertNotIn("</script><img", self.c.get(self.path + "/export.html").text)

    def test_workflow(self):
        result = self.c.post("/api/workflow", json={}).json()
        self.assertEqual(len(result["leads"]), 6)
        self.assertIn("quote", result["leads"][0])

    def test_bad_inputs(self):
        for data in [
            {"market": "法国"},
            {"mode": "live"},
            {"mode": "import"},
            {
                "mode": "import",
                "rows": [
                    {
                        "source": "curated",
                        "url": "https://example.org",
                        "quote": "fake source",
                    }
                ],
            },
        ]:
            self.assertEqual(self.c.post("/api/jobs", json=data).status_code, 422)

    def test_access(self):
        self.assertEqual(
            self.c.get(self.path, headers={"Origin": "https://evil.org"}).status_code,
            403,
        )
        with patch.dict(os.environ, {"TL_API_KEY": "test"}):
            self.assertEqual(self.c.get(self.path).status_code, 401)
            self.assertEqual(
                self.c.get(self.path, headers={"X-TradeLens-Key": "test"}).status_code,
                200,
            )

    def test_missing(self):
        self.assertEqual(self.c.get("/api/jobs/absent").status_code, 404)
