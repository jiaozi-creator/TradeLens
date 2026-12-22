"""Derived audit information. Raw results are immutable. One transaction publishes both index and result."""

import json
import re
from datetime import date

from .intelligence import norm

SCHEMA = """
CREATE TABLE IF NOT EXISTS publications(job TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE, n INTEGER NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS corpus USING fts5(
 job UNINDEXED, lead UNINDEXED, eid UNINDEXED, title, excerpt, notes, tokenize='unicode61 remove_diacritics 2'
);
CREATE TABLE IF NOT EXISTS excerpts(
 job TEXT REFERENCES publications(job) ON DELETE CASCADE, lead TEXT, eid TEXT,
 name TEXT, market TEXT, product TEXT, entity TEXT, body TEXT,
 PRIMARY KEY(job,eid));
CREATE INDEX IF NOT EXISTS excerpt_entity ON excerpts(market,entity);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status,created);
"""


def terms(text):
    # Tokenize CJK characters without a dictionary dependency.
    return re.findall(r"[\u4e00-\u9fff]|[^\W_\u4e00-\u9fff]+", norm(text))


def tokenize(text):
    return " ".join(terms(text))


def publish(c, jid, result):
    market, product = c.execute(
        "SELECT json_extract(request,'$.market'),json_extract(request,'$.product') FROM jobs WHERE id=?",
        (jid,),
    ).fetchone()
    records = [
        (
            jid,
            l["id"],
            e["eid"],
            tokenize(l["name"] + " " + e["topic"] + " " + e["site"]),
            tokenize(e["quote"]),
            tokenize(e["note"] + " " + e["label"] + " " + l["entity"]),
        )
        for l in result["leads"]
        for e in l["evidence"]
    ]
    c.execute("INSERT INTO publications VALUES (?,?)", (jid, len(records)))
    c.executemany(
        "INSERT INTO corpus(job,lead,eid,title,excerpt,notes) VALUES (?,?,?,?,?,?)",
        records,
    )

    c.executemany(
        "INSERT INTO excerpts VALUES (?,?,?,?,?,?,?,?)",
        [
            (
                jid,
                l["id"],
                e["eid"],
                l["name"],
                market,
                product,
                l["entity"],
                json.dumps(e, ensure_ascii=False),
            )
            for l in result["leads"]
            for e in l["evidence"]
        ],
    )


def migrate(c):
    for row in c.execute("""SELECT id,result FROM jobs WHERE status='done' AND result IS NOT NULL
        AND NOT EXISTS (SELECT 1 FROM publications WHERE job=jobs.id)""").fetchall():
        publish(c, row["id"], json.loads(row["result"]))


def lookup(c, q, market=""):
    parts = re.findall(r"[\u4e00-\u9fff]+|[^\W_\u4e00-\u9fff]+", norm(q))[:12]
    expr = " AND ".join('"' + tokenize(p) + '"' for p in parts)
    if not expr:
        return []
    rows = c.execute(
        """SELECT x.* FROM corpus JOIN excerpts x
        ON x.job=corpus.job AND x.eid=corpus.eid
        WHERE corpus MATCH ? AND (?='' OR x.market=?)
        ORDER BY bm25(corpus,0,0,0,5,2,1),corpus.rowid DESC LIMIT 100""",
        (expr, market, market),
    )
    result = []
    for row in rows:
        x = dict(row)
        e = json.loads(x.pop("body"))
        result.append(dict(**x, quote=e["quote"], date=e["date"], topic=e["topic"]))
    return result


def archive(store, market, q):
    # Retain full context for the matched subjects, including negative statements.
    with store.db() as c:
        matches = lookup(c, q, market)
        entities = list(dict.fromkeys(r["entity"] for r in matches))[:25]
        rows = []
        seen = set()
        for entity in entities:
            for old in c.execute(
                """SELECT * FROM excerpts WHERE market=? AND entity=?
                 ORDER BY rowid DESC""",
                (market, entity),
            ):
                e = json.loads(old["body"])
                if e["source"] == "archive" or e["fingerprint"] in seen:
                    continue
                seen.add(e["fingerprint"])
                rows.append({**e, "name": old["name"], "parent": old["job"]})
                if len(rows) >= 1000:
                    break
            if len(rows) >= 1000:
                break
    return {"rows": rows, "hits": len(matches), "domains": len(entities)}


def risk(e):
    t = norm(e["quote"])
    if re.search(
        r"\b(no|not|never|cancel\w*|denied|nicht|kein\w*|expired|closed|without)\b|取消|未签|否认|已截止|尚未|不采购",
        t,
    ):
        return "negative"
    return "positive" if e["level"] != "unknown" else "unresolved"


def conflicts(l):
    """Surface tension only within a single predicate. This is triage, not entailment."""
    pairs = []
    predicates = {
        "agreement": r"purchase agreement|signed an order|采购协议|kaufvertrag",
        "rfq": r"\brfq\b|request for quotation|ausschreibung|招标|询价",
        "pilot": r"\b(pilot\w*|testing|trial\w*|erprobt)\b|试点|试验",
    }
    for level, pattern in predicates.items():
        positive = [x for x in l["evidence"] if x["level"] == level]
        negative = [
            x
            for x in l["evidence"]
            if x["hit"]
            and risk(x) == "negative"
            and re.search(pattern, norm(x["quote"]))
        ]
        for a in positive:
            for b in negative:
                if a["site"] and b["site"] and norm(a["site"]) != norm(b["site"]):
                    continue
                pairs.append([a["eid"], b["eid"]])
                if len(pairs) >= 20:
                    return pairs
    return pairs


def enrich(job):
    for l in job.get("leads", []):
        pairs = conflicts(l)
        l["conflicts"] = pairs
        flags = []
        for e in l["evidence"]:
            e["polarity"] = risk(e)
        top = l["lead"]
        d = top["date"]
        if pairs:
            flags.append("疑似矛盾")
        if not d:
            flags.append("日期缺失")
        elif (
            date.fromisoformat(job["spec"]["asof"])
            - date.fromisoformat(d + "-01" if len(d) == 7 else d)
        ).days > 730:
            flags.append("超过两年")
        if len({e["canonical"] for e in l["evidence"]}) < 2:
            flags.append("单页来源")
        if top["source"] != "curated":
            flags.append("主体待核")
        if not top["hit"]:
            flags.append("主题未命中")
        l["flags"] = flags
        l["blocked"] = bool(
            pairs and (l["status"] != "accepted" or not l["comment"].strip())
        )
        if l["blocked"] or l["status"] == "rejected":
            l["draft"] = ""
        if pairs:
            l["grade"] = "待核"
    return job


def compare(old, new):
    if any(old["spec"][k] != new["spec"][k] for k in ["product", "market"]):
        raise ValueError("请选择同市场、同产品的任务")

    def index(j):
        mapping = {}
        for l in j["leads"]:
            pages = mapping.setdefault(l["entity"], {})
            for e in l["evidence"]:
                pages.setdefault(e["canonical"], {})[e["fingerprint"]] = e["quote"]
        return mapping

    a, b = index(old), index(new)
    changes = []
    for entity in sorted(a.keys() | b.keys()):
        before = a.get(entity, {})
        after = b.get(entity, {})
        for url in sorted(before.keys() | after.keys()):
            if before.get(url) == after.get(url):
                continue
            kind = (
                "新增"
                if url not in before
                else "本次未见"
                if url not in after
                else "引文变化"
            )
            changes.append(
                dict(
                    entity=entity,
                    url=url,
                    kind=kind,
                    before=list(before.get(url, {}).values()),
                    after=list(after.get(url, {}).values()),
                )
            )
    return changes
