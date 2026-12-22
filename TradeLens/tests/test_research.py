import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tradelens.api import Task, create_app
from tradelens.exports import workbook
from tradelens.intelligence import ROOT
from tradelens.research import compare, lookup
from tradelens.service import Conflict, Store, run_one


class Research(unittest.TestCase):
    def setUp(self):
        self.folder = self.enterContext(TemporaryDirectory())
        self.store = Store(Path(self.folder) / "data.db")
        self.rows = json.loads((ROOT / "examples/conflict.json").read_text("utf8"))

    def go(self, **kwargs):
        spec = Task(**kwargs).spec()
        jid = self.store.submit(spec, None)
        run_one(self.store)
        job = self.store.read(jid)
        self.assertEqual(job["status"], "done", job.get("error"))
        return job

    def test_fts(self):
        self.go()
        with self.store.db() as c:
            self.assertTrue(lookup(c, "焊接"))
            self.assertEqual(lookup(c, "humanOID robots")[0]["name"], "Mercedes-Benz")
            self.assertEqual(lookup(c, '""" + ***'), [])
            self.assertEqual(lookup(c, "焊接", "美国"), [])

    def test_context(self):
        a = self.go(mode="import", rows=self.rows)
        b = self.go(mode="archive", keyword="signed")
        self.assertEqual(b["unique"], 2)
        self.assertTrue(b["leads"][0]["blocked"])
        self.assertTrue(all(e["parent"] == a["id"] for e in b["leads"][0]["evidence"]))
        self.assertEqual(self.go(mode="archive", keyword="signed")["inputs"], 2)

    def test_conflict(self):
        j = self.go(mode="import", rows=self.rows)
        l = j["leads"][0]
        self.assertEqual(len(l["conflicts"]), 1)
        self.assertEqual(l["draft"], "")
        self.assertEqual(
            load_workbook(io.BytesIO(workbook(j))).worksheets[2].max_row, 2
        )
        with self.assertRaises(Conflict):
            self.store.review(j["id"], l["id"], 0, "accepted", "  ")
        fixed = self.store.review(j["id"], l["id"], 0, "accepted", "联系前核实变更范围")
        self.assertTrue(fixed["leads"][0]["draft"])
        self.assertTrue(fixed["leads"][0]["conflicts"])

    def test_same_domain_different_sites(self):
        j = self.go(
            mode="import", rows=[self.rows[0], dict(self.rows[1], site="Munich")]
        )
        self.assertFalse(j["leads"][0]["conflicts"])

    def test_migration(self):
        a = self.go()
        with self.store.db(True) as c:
            c.execute("DROP TABLE excerpts")
            c.execute("DROP TABLE publications")
            c.execute("DROP TABLE corpus")
        for i in range(2):
            reopened = Store(self.store.path)
            with reopened.db() as c:
                self.assertEqual(
                    c.execute("SELECT count(*) FROM corpus").fetchone()[0], 8
                )
            self.assertEqual(reopened.read(a["id"])["unique"], 8)

    def test_atomic_rollback(self):
        jid = self.store.submit(Task().spec(), None)
        self.store.claim()
        with patch("tradelens.research.publish", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.store.finish(jid, 1, "done", {"leads": []})
        self.assertEqual(self.store.read(jid)["status"], "running")

    def test_compare(self):
        a = self.go(mode="import", rows=self.rows)
        b = self.go(
            mode="import",
            rows=[
                dict(self.rows[0], quote="Testing robots at the Berlin plant."),
                dict(self.rows[1], url="https://atlas.example.org/another"),
            ],
        )
        changes = compare(a, b)
        self.assertEqual({x["kind"] for x in changes}, {"新增", "引文变化", "本次未见"})
        self.assertEqual(compare(b, b), [])
        with self.assertRaises(ValueError):
            compare(b, self.go(mode="cloud", product="AI 数据中心"))

    def test_cloud(self):
        j = self.go(mode="cloud", product="AI 数据中心")
        self.assertEqual((len(j["leads"]), j["unique"]), (4, 5))
        self.assertEqual(j["leads"][0]["lead"]["level"], "expansion")

    def test_csv(self):
        with TestClient(create_app(self.store.path)) as c:
            payload = (ROOT / "web/import.csv").read_text("utf8")
            self.assertIn(
                ", Germany",
                c.post("/api/parse-csv", json={"text": payload}).json()["rows"][0][
                    "quote"
                ],
            )
            for data in [
                "url,url,quote\nx,y,z",
                "url,quote,level\nx,y,z",
                "url,quote\nabc",
            ]:
                self.assertEqual(
                    c.post("/api/parse-csv", json={"text": data}).status_code, 422
                )

    def test_provider_protocol_through_transport(self):
        """Execute actual adapters, substituting network at HTTP transport only."""
        import os

        import httpx

        client = httpx.Client
        calls = []

        def handler(req):
            if req.method == "GET":
                self.assertEqual(req.headers["X-Subscription-Token"], "test-search")
                q = req.url.params["q"]
                calls.append(q)
                r = self.rows[1 if q.startswith("site:") else 0]
                return httpx.Response(
                    200,
                    json={
                        "web": {
                            "results": [
                                dict(
                                    title=r["topic"],
                                    url=r["url"],
                                    description=r["quote"],
                                )
                            ]
                        }
                    },
                )
            payload = json.loads(req.content)
            name = payload["tools"][0]["function"]["name"]
            calls.append(name)
            if name == "plan_search":
                args = {"queries": ["Germany robotics", "Deutschland Robotik"]}
            else:
                context = json.loads(payload["messages"][1]["content"])
                eid = next(iter(context["sources"]))
                args = {
                    "items": [
                        dict(
                            eid=eid,
                            quote="purchase agreement",
                            question="是否存在后续澄清？",
                        ),
                        dict(
                            eid=eid, quote="a fabricated quote", question="引用成立吗？"
                        ),
                    ]
                }
            tool = {"function": {"name": name, "arguments": json.dumps(args)}}
            return httpx.Response(
                200, json={"choices": [{"message": {"tool_calls": [tool]}}]}
            )

        with (
            patch.dict(
                os.environ,
                {
                    "BRAVE_API_KEY": "test-search",
                    "LLM_API_KEY": "test-model",
                    "ALLOWED_HOSTS": "",
                    "LLM_BASE": "https://mock.example.org/v1",
                },
            ),
            patch(
                "tradelens.connectors.httpx.Client",
                side_effect=lambda **kw: client(
                    transport=httpx.MockTransport(handler), **kw
                ),
            ),
        ):
            j = self.go(mode="live", ai=True)
        self.assertEqual(len(calls), 8)
        self.assertEqual(calls[0], "plan_search")
        self.assertEqual(calls[-1], "flag_evidence")
        self.assertTrue(calls[-2].startswith("site:atlas.example.org"))
        self.assertEqual(j["unique"], 2)
        self.assertTrue(j["leads"][0]["blocked"])
        self.assertEqual(j["leads"][0]["ai"]["quote"], "purchase agreement")
        self.assertNotIn("test-model", json.dumps(j))
