"""SQLite durable jobs with idempotency, conditional writes and immutable source snapshots."""

import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from . import connectors as net
from . import research
from .intelligence import ROOT, TERMS, VERSION, evidence, keywords, now, summarize


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class Conflict(Exception):
    pass


class Missing(Exception):
    pass


class Lost(Exception):
    pass


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as c:
            c.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS jobs(
              id TEXT PRIMARY KEY, code TEXT UNIQUE, request TEXT NOT NULL,
              created TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
              available REAL NOT NULL DEFAULT 0, lease REAL NOT NULL DEFAULT 0,
              gen INTEGER NOT NULL DEFAULT 0, result TEXT, error TEXT);
            CREATE INDEX IF NOT EXISTS ready ON jobs(status,available,lease);
            CREATE TABLE IF NOT EXISTS stages(
              job TEXT REFERENCES jobs(id) ON DELETE CASCADE, name TEXT,
              body TEXT NOT NULL, duration INTEGER NOT NULL, stamp TEXT NOT NULL,
              PRIMARY KEY(job,name));
            CREATE TABLE IF NOT EXISTS reviews(
              job TEXT REFERENCES jobs(id) ON DELETE CASCADE, lead TEXT,
              rev INTEGER, status TEXT, comment TEXT, stamp TEXT,PRIMARY KEY(job,lead,rev));
            """)

            c.executescript(research.SCHEMA)
        with self.db(True) as c:
            research.migrate(c)

    @contextmanager
    def db(self, write=False):
        c = sqlite3.connect(self.path, timeout=8, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        try:
            c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    def submit(self, spec, key):
        request = dump(spec)
        with self.db(True) as c:
            row = c.execute(
                "SELECT id,request FROM jobs WHERE code=?", (key,)
            ).fetchone()
            if row:
                original = json.loads(row["request"])
                if {k: v for k, v in original.items() if k != "asof"} != {
                    k: v for k, v in spec.items() if k != "asof"
                }:
                    raise Conflict("相同请求标识对应不同参数")
                return row["id"]
            jid = uuid.uuid4().hex
            c.execute(
                "INSERT INTO jobs(id,code,request,created) VALUES(?,?,?,?)",
                (jid, key, request, now()),
            )
            return jid

    def claim(self):
        t = time.time()
        with self.db(True) as c:
            row = c.execute(
                """SELECT * FROM jobs WHERE
              (status='queued' and available<=?) OR (status='running' and lease<=?)
              ORDER BY created,rowid LIMIT 1""",
                (t, t),
            ).fetchone()
            if not row:
                return None
            jid = row["id"]
            if row["gen"] >= 3:
                c.execute(
                    "UPDATE jobs SET status='failed',error='中断或重试次数超限' WHERE id=?",
                    (jid,),
                )
                return None
            c.execute(
                "UPDATE jobs SET status='running',gen=gen+1,lease=?,error=NULL WHERE id=?",
                (t + 150, jid),
            )
            return jid, row["gen"] + 1, json.loads(row["request"])

    @staticmethod
    def _guard(c, jid, gen):
        n = c.execute(
            """UPDATE jobs SET lease=? WHERE id=? AND gen=? AND status='running' AND lease>?""",
            (time.time() + 150, jid, gen, time.time()),
        ).rowcount
        if n != 1:
            raise Lost()

    def stage(self, jid, gen, name, fn):
        with self.db(True) as c:
            self._guard(c, jid, gen)
            old = c.execute(
                "SELECT body FROM stages WHERE job=? AND name=?", (jid, name)
            ).fetchone()
            if old:
                return json.loads(old[0])
        start = time.monotonic()
        value = fn()
        ms = round((time.monotonic() - start) * 1000)
        with self.db(True) as c:
            self._guard(c, jid, gen)
            c.execute(
                "INSERT INTO stages VALUES(?,?,?,?,?)",
                (jid, name, dump(value), ms, now()),
            )
        return value

    def finish(self, jid, gen, status, result=None, error=None):
        with self.db(True) as c:
            self._guard(c, jid, gen)
            c.execute(
                "UPDATE jobs SET status=?,result=?,error=?,available=?,lease=0 WHERE id=?",
                (
                    status,
                    dump(result) if result else None,
                    error,
                    time.time() + 2**gen,
                    jid,
                ),
            )

            if status == "done" and result:
                research.publish(c, jid, result)

    def cancel(self, jid):
        with self.db(True) as c:
            if not c.execute(
                """UPDATE jobs SET status='cancelled',gen=gen+1 WHERE id=?
                              AND status in ('queued','running')""",
                (jid,),
            ).rowcount:
                raise Conflict("任务已结束")

    def list(self):
        with self.db() as c:
            return [
                dict(x)
                for x in c.execute("""SELECT id,created,status,json_extract(request,'$.market') market,
              json_extract(request,'$.product') product FROM jobs ORDER BY rowid DESC LIMIT 50""")
            ]

    def read(self, jid):
        with self.db() as c:
            row = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
            if not row:
                raise Missing()
            spec = json.loads(row["request"])
            out = {k: row[k] for k in ("id", "status", "error", "created", "gen")}
            out["spec"] = {k: v for k, v in spec.items() if k != "rows"}
            out["trace"] = [
                dict(x)
                for x in c.execute(
                    "SELECT name,duration,stamp FROM stages WHERE job=? ORDER BY rowid",
                    (jid,),
                )
            ]
            out.update(json.loads(row["result"] or "{}"))
            for stage in out["trace"]:
                if stage["name"] in (
                    "档案命中统计",
                    "单页信号复查计划",
                    "检索计划",
                    "正反引文核查",
                    "模型证据核验",
                ) or stage["name"].startswith(("搜索 ", "补充核查 ")):
                    value = json.loads(
                        c.execute(
                            "SELECT body FROM stages WHERE job=? AND name=?",
                            (jid, stage["name"]),
                        ).fetchone()[0]
                    )
                    if isinstance(value, dict):
                        stage["summary"] = (
                            f"初查 {value['matches']} 条 · {value['domains']} 个来源域 · 补查后共 {value['expanded']} 条"
                        )
                    elif stage["name"] == "正反引文核查":
                        stage["summary"] = (
                            f"标记 {sum(bool(x['pairs']) for x in value)} 个对象"
                        )
                    elif stage["name"] in ("单页信号复查计划", "检索计划"):
                        stage["summary"] = " / ".join(value) or "无需补查"
                    else:
                        stage["summary"] = f"返回 {len(value)} 条"
            log = [
                dict(x)
                for x in c.execute(
                    "SELECT lead,status,comment,rev,stamp FROM reviews WHERE job=? ORDER BY rowid",
                    (jid,),
                )
            ]
            latest = {x["lead"]: x for x in log}
            for lead in out.get("leads", []):
                if lead["id"] in latest:
                    lead.update(
                        {k: v for k, v in latest[lead["id"]].items() if k != "lead"}
                    )
            out["history"] = log
            return research.enrich(out)

    def review(self, jid, lid, rev, status, comment):
        with self.db(True) as c:
            row = c.execute(
                "SELECT result FROM jobs WHERE id=? AND status='done'", (jid,)
            ).fetchone()
            if not row or not any(r["id"] == lid for r in json.loads(row[0])["leads"]):
                raise Missing()
            target = next(r for r in json.loads(row[0])["leads"] if r["id"] == lid)
            if (
                status == "accepted"
                and research.conflicts(target)
                and not comment.strip()
            ):
                raise Conflict("存在矛盾引文，请先填写复核依据")
            last = c.execute(
                "SELECT coalesce(max(rev),0) FROM reviews WHERE job=? AND lead=?",
                (jid, lid),
            ).fetchone()[0]
            if last != rev:
                raise Conflict("记录已被更新，请刷新")
            c.execute(
                "INSERT INTO reviews VALUES(?,?,?,?,?,?)",
                (jid, lid, rev + 1, status, comment, now()),
            )
        return self.read(jid)


def execute(store, jid, gen, spec):
    product, market, mode = spec["product"], spec["market"], spec["mode"]
    warnings = []

    def step(name, fn):
        return store.stage(jid, gen, name, fn)

    def optional(name, fn, default):
        try:
            return step(name, fn)
        except (net.Temporary, net.Rejected, ValueError, OSError, LookupError):
            warnings.append(name + " 未完成，已保留可用证据")
            return default

    extra = (
        optional("模型规划", lambda: net.plan(market, product), [])
        if spec["ai"] and mode == "live"
        else []
    )
    queries = step(
        "检索计划",
        lambda: (
            [spec["keyword"]] if mode == "archive" else keywords(product, market, extra)
        ),
    )
    pairs = []
    if mode in ("sample", "cloud"):
        items = step(
            "已核验资料回放",
            lambda: json.loads(
                (
                    ROOT
                    / (
                        "examples/cloud.json"
                        if mode == "cloud"
                        else "examples/germany.json"
                    )
                ).read_text("utf-8")
            ),
        )
        pairs = [("curated", x) for x in items]
    elif mode == "archive":
        queries = [spec["keyword"]]
        data = step(
            "本地全文检索与同主体补查",
            lambda: research.archive(store, market, spec["keyword"]),
        )
        if not data["rows"]:
            raise net.Rejected("当前市场没有匹配的历史引文，请更换检索词")
        pairs = [("archive", x) for x in data["rows"]]
        step(
            "档案命中统计",
            lambda: dict(
                matches=data["hits"], domains=data["domains"], expanded=len(pairs)
            ),
        )
    elif mode == "import":
        pairs = [("import", x) for x in step("用户资料", lambda: spec["rows"])]
    else:
        successes = 0
        for i, q in enumerate(queries):
            try:
                items = step("搜索 " + str(i + 1), lambda: net.discover(q))
                pairs.extend(("snippet", x) for x in items)
                successes += 1
            except net.Temporary:
                if gen < 3:
                    raise
                warnings.append("搜索 " + str(i + 1) + " 超时或限流")
        if not successes:
            raise net.Rejected("上游搜索全部失败")

        # Feedback pass. Only high-value, single-page domains receive one follow-up.
        # Persist the plan itself so a retry cannot silently change a tool's arguments.
        def follow_up():
            groups = {}
            for _, item in pairs:
                e = evidence(item, "snippet", product, date.fromisoformat(spec["asof"]))
                if e["level"] != "unknown":
                    groups.setdefault(e["entity"], set()).add(e["canonical"])
            return [
                f"site:{domain} {TERMS.get(product, [product])[0]} supplier procurement"
                for domain, pages in groups.items()
                if len(pages) == 1
            ][:2]

        follow = step("单页信号复查计划", follow_up)
        for i, q in enumerate(follow):
            items = optional("补充核查 " + str(i + 1), lambda: net.discover(q), [])
            pairs.extend(("snippet", x) for x in items)
        queries = queries + follow
        allowed = set(
            x.strip().lower() for x in os.getenv("ALLOWED_HOSTS", "").split(",")
        )
        used = set()
        for kind, x in list(pairs):
            host = urlsplit(x["url"]).hostname
            if host not in allowed or host in used or len(used) >= 4:
                continue
            used.add(host)
            excerpt = optional(
                "读取 " + host, lambda: net.page_text(x["url"], product), None
            )
            if excerpt:
                pairs.insert(0, ("page", {**x, "quote": excerpt}))

    def clean():
        result = []
        bad = []
        for i, (kind, x) in enumerate(pairs):
            try:
                result.append(
                    evidence(x, kind, product, date.fromisoformat(spec["asof"]))
                )
            except (ValueError, TypeError, KeyError, UnicodeError):
                bad.append(i + 1)
        return {"items": result, "invalid": bad}

    data = step("格式验证与信号分级", clean)
    if data["invalid"]:
        warnings.append("无效输入行（从 1 开始）：" + str(data["invalid"][:40]))
    if pairs and not data["items"]:
        raise net.Rejected("没有可用资料，请检查日期、HTTPS 链接和原文")
    leads = step("实体归并与评分", lambda: summarize(data["items"], market, product))

    def assess():
        return [{"name": l["name"], "pairs": research.conflicts(l)} for l in leads]

    checks = step("正反引文核查", assess)
    if any(x["pairs"] for x in checks):
        warnings.append("发现同主题正反表述，请核实时间、对象与项目范围。")
    if spec["ai"]:
        notes = optional(
            "模型证据核验",
            lambda: net.analyst(market, product, [x["lead"] for x in leads]),
            [],
        )
        for lead in leads:
            lead["ai"] = next(
                (x for x in notes if x["eid"] == lead["lead"]["eid"]), None
            )
        if not notes:
            warnings.append("未获得通过逐字校验的模型建议")
    return dict(
        leads=leads,
        queries=queries,
        warnings=warnings,
        inputs=len(pairs),
        invalid=len(data["invalid"]),
        unique=sum(len(l["evidence"]) for l in leads),
        version=VERSION,
    )


def run_one(store):
    job = store.claim()
    if not job:
        return False
    jid, gen, spec = job
    try:
        try:
            store.finish(jid, gen, "done", execute(store, *job))
        except net.Temporary as e:
            store.finish(jid, gen, "queued" if gen < 3 else "failed", error=str(e))
        except net.Rejected as e:
            store.finish(jid, gen, "failed", error=str(e))
        except Lost:
            raise
        except Exception as exc:
            store.finish(jid, gen, "failed", error="执行错误：" + type(exc).__name__)
    except Lost:
        pass
    return True


def worker(store, stop):
    while not stop.is_set():
        try:
            if not run_one(store):
                stop.wait(0.4)
        except sqlite3.OperationalError:
            stop.wait(1)
