"""Pure, versioned ranking. Generated language cannot change scores or the source registry."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent.parent
VERSION = "2026.12-r3"
TERMS = {
    "AI 数据中心": [
        "AI data center",
        "Rechenzentrum",
        "AI Cloud",
        "KI-Infrastruktur",
        "Cloud-Infrastruktur",
        "data centre",
        "AI factory",
    ],
    "工业机器人": [
        "industrial robots",
        "Industrieroboter",
        "robot",
        "roboter",
        "humanoid",
        "机器人",
    ],
    "机器视觉": ["machine vision", "Bildverarbeitung", "visual inspection", "机器视觉"],
    "仓储自动化": [
        "warehouse automation",
        "Lagerautomatisierung",
        "intralogistics",
        "仓储自动化",
    ],
    "光伏逆变器": ["solar inverter", "Wechselrichter", "光伏逆变器"],
}
MARKETS = {
    "德国": ["Germany", "Deutschland"],
    "法国": ["France", "France"],
    "美国": ["United States", "USA"],
    "英国": ["United Kingdom", "UK"],
    "日本": ["Japan", "日本"],
}
LEVELS = {
    "agreement": ("已披露协议", 25),
    "expansion": ("扩容公告", 18),
    "operation": ("设施投运", 15),
    "build": ("建设进展", 14),
    "pilot": ("试验或验证", 16),
    "use": ("技术应用", 10),
    "plan": ("规划线索", 7),
    "rfq": ("询价待核实", 20),
    "unknown": ("信息不足", 0),
}
# Only pre-verified aliases are folded across hosts. Never guess the last two domain components.
REGISTRY = {
    "www.telekom.com": ("telekom.com", "Deutsche Telekom"),
    "news.microsoft.com": ("microsoft.com", "Microsoft"),
    "blog.google": ("blog.google", "Google"),
    "press.aboutamazon.com": ("aboutamazon.com", "Amazon"),
    "www.press.bmwgroup.com": ("bmwgroup.com", "BMW Group"),
    "uploads.audi-mediacenter.com": ("audi-mediacenter.com", "Audi"),
    "www.volkswagen-newsroom.com": ("volkswagen-newsroom.com", "Volkswagen"),
    "group.mercedes-benz.com": ("mercedes-benz.com", "Mercedes-Benz"),
    "newsroom.porsche.com": ("porsche.com", "Porsche"),
    "www.schaeffler.com": ("schaeffler.com", "Schaeffler"),
}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def norm(s):
    return " ".join(unicodedata.normalize("NFKC", s).casefold().split())


def canonical(raw):
    if not isinstance(raw, str) or len(raw) > 2048 or re.search(r"[\x00-\x20\\]", raw):
        raise ValueError("URL 格式错误")
    u = urlsplit(raw)
    if (
        u.scheme != "https"
        or not u.hostname
        or u.username is not None
        or u.port not in (443, None)
    ):
        raise ValueError("仅接受 HTTPS 公共来源")
    host = u.hostname.encode("idna").decode().lower().rstrip(".")
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]*\.[a-z]{2,}", host):
        raise ValueError("无效来源域名")
    pairs = [
        (k, v)
        for k, v in parse_qsl(u.query, keep_blank_values=True)
        if not k.lower().startswith("utm_")
        and k.lower() not in ("gclid", "fbclid", "trk")
    ]
    return urlunsplit(("https", host, u.path or "/", urlencode(sorted(pairs)), ""))


def keywords(product, market, extra=()):
    variants = TERMS.get(product, [product, product])
    regions = MARKETS.get(market, [market, market])
    queries = [
        f'{regions[0]} "{variants[0]}" manufacturing pilot factory',
        f'{regions[1]} "{variants[1]}" Produktion Investition',
        f"{market} {product} 工厂 应用 采购 公告",
    ]
    if product == "AI 数据中心":
        queries = [
            f"{regions[0]} data center expansion supplier announcement",
            f"{regions[1]} Rechenzentrum Ausbau Investition",
            f"{market} AI 数据中心 扩容 投运 公告",
        ]
    return list(dict.fromkeys(queries + list(extra)))[:5]


def classify(text, match):
    if not match:
        return "unknown"
    t = norm(text)
    if re.search(
        r"\b(no|not|never|nicht|kein\w*|cancel\w*|denied|expired|closed|without)\b|未签|未采购|取消|否认|不采购|已截止|并未|暂无|尚未",
        t,
    ):
        return "unknown"
    rules = [
        ("expansion", r"is expanding|扩容公告"),
        ("operation", r"resources are now available|正式投运"),
        ("build", r"wir errichten|正在建设"),
        ("agreement", r"purchase agreement|signed an order|采购协议|kaufvertrag"),
        ("rfq", r"\brfq\b|request for quotation|ausschreibung|招标|询价"),
        ("pilot", r"\b(pilot\w*|testing|trial\w*|erprobt)\b|试点|试验"),
        ("plan", r"will be used|plans to|plant den|plant aws|investiert|计划|拟引进"),
        (
            "use",
            r"\b(uses?|operates?|takes over|bearbeiten|perform|integration|installed|automated)\b|使用|已投产",
        ),
    ]
    return next((k for k, r in rules if re.search(r, t)), "unknown")


def evidence(row, origin, product, asof):
    url = canonical(row["url"])
    host = urlsplit(url).hostname
    key, default = REGISTRY.get(
        host, (host.removeprefix("www."), host.removeprefix("www."))
    )
    trusted = origin == "curated" and host in REGISTRY
    quote = " ".join(row["quote"].split())
    if not 8 <= len(quote) <= 1200:
        raise ValueError("引文长度须为 8–1200 字符")
    published = row.get("date", "")
    if published:
        if not re.fullmatch(r"\d{4}-\d\d(-\d\d)?", published):
            raise ValueError("日期格式应为 YYYY-MM 或 YYYY-MM-DD")
        d = date.fromisoformat(published + ("-01" if len(published) == 7 else ""))
        days = (asof - d).days
        if days < 0:
            raise ValueError("发布时间晚于基准日")
        fresh = 20 if days <= 365 else 12 if days <= 730 else 5 if days <= 1460 else 0
    else:
        fresh = 0
    terms = [product, *TERMS.get(product, [])]
    hit = next((t for t in terms if norm(t) in norm(quote)), None)
    level = classify(quote, hit)
    reason = {
        "相关性": 35 if hit else 0,
        "业务信号": LEVELS[level][1],
        "时效": fresh,
        "来源": 15 if trusted else 5,
    }
    return dict(
        entity=key,
        name=default if host in REGISTRY else row.get("name") or default,
        site=row.get("site", ""),
        date=published,
        topic=row.get("topic", ""),
        url=row["url"],
        quote=quote,
        source=origin,
        parent=row.get("parent", ""),
        canonical=url,
        level=level,
        label=LEVELS[level][0],
        captured=row.get("captured") or now(),
        note=row.get("note", ""),
        angle=row.get("angle", ""),
        next=row.get("next", ""),
        basis=reason,
        hit=hit or "",
        points=sum(reason.values()),
        fingerprint=digest(url + "\n" + norm(quote)),
        eid=digest(url + "\n" + norm(quote))[:14],
    )


def summarize(records, market, product):
    groups = {}
    seen = set()
    # Prefer dated sources and full extracts over lower-quality syndicated copies.
    for r in sorted(
        records,
        key=lambda x: (x["points"], x["source"] == "page", x["date"], x["eid"]),
        reverse=True,
    ):
        marker = (r["entity"], norm(r["quote"]))
        if marker in seen:
            continue
        seen.add(marker)
        groups.setdefault(r["entity"], []).append(r)
    result = []
    for entity, rows in groups.items():
        rows.sort(key=lambda r: (r["points"], r["date"], r["eid"]), reverse=True)
        top = rows[0]
        bonus = 5 if len({x["canonical"] for x in rows if x["hit"]}) >= 2 else 0
        score = top["points"] + bonus
        grade = "A" if score >= 85 else "B" if score >= 65 else "C"
        if not top["hit"] or top["source"] != "curated" or top["level"] == "unknown":
            grade = "待核"
        reasons = {**top["basis"], "多页面": bonus}
        company = top["name"]
        phrase = top["angle"] or "your manufacturing operations"
        offered = TERMS.get(product, [product])[0]
        draft = (
            f"Subject: A question about {phrase}\n\nHello {company} team,\n\n"
            f"I am researching {offered} and would like to understand how your team evaluates "
            f"potential partners for {phrase}. Are there technical requirements or a supplier "
            "registration process that we should review first?\n\n"
            "If a different team handles these questions, could you point me to the appropriate public channel?"
            "\n\nBest regards,\n[Your name]"
        )
        result.append(
            dict(
                id=digest(entity)[:16],
                entity=entity,
                name=company,
                market=market,
                score=score,
                grade=grade,
                reasons=reasons,
                lead=top,
                evidence=rows,
                draft=draft,
                status="pending",
                comment="",
                rev=0,
            )
        )
    return sorted(
        result, key=lambda r: (r["grade"] == "待核", -r["score"], r["entity"])
    )
