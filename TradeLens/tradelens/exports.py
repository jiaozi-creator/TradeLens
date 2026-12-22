import io
import json

import xlsxwriter

from .intelligence import ROOT


def report(job):
    def read(name):
        return (ROOT / "web" / name).read_text("utf-8")

    data = json.dumps(job, ensure_ascii=False).replace("<", r"\u003c")
    return (
        read("index.html")
        .replace(
            '<link rel="stylesheet" href="/assets/style.css">',
            "<style>" + read("style.css") + "</style>",
        )
        .replace(
            '<script src="/assets/app.js"></script>',
            "<script>window.SAMPLE=" + data + ";\n" + read("app.js") + "</script>",
        )
    )


def workbook(job):
    stream = io.BytesIO()
    book = xlsxwriter.Workbook(
        stream,
        {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False},
    )

    def fmt(**kw):
        return book.add_format(
            dict(
                font_name="Microsoft YaHei",
                font_size=10,
                valign="vcenter",
                text_wrap=True,
                **kw,
            )
        )

    title = fmt(bg_color="#113449", font_color="white", bold=True)
    header = fmt(bg_color="#087B71", font_color="white", bold=True)
    link = fmt(font_color="#066BA1", underline=True)
    stripe = [fmt(bg_color=c, font_color="#143450") for c in ("#F0F7F7", "#FFFFFF")]
    s = job["spec"]

    def sheet(name, columns, widths, rows, height=54):
        ws = book.add_worksheet(name)
        ws.hide_gridlines(2)
        ws.freeze_panes(2, 1)
        ws.merge_range(
            0,
            0,
            0,
            len(columns) - 1,
            f"TRADELENS   /   {s['market']} · {s['product']}    |    {s['asof']}    |    调研优先级不代表采购意愿",
            title,
        )
        ws.set_row(0, 34)
        ws.set_row(1, 26)
        for i, h in enumerate(columns):
            ws.set_column(i, i, widths[i])
            ws.write_string(1, i, h, header)
        for i, row in enumerate(rows, 2):
            ws.set_row(i, height)
            for j, v in enumerate(row):
                if isinstance(v, tuple):
                    ws.write_url(i, j, v[0], link, "查看原文 ↗")
                elif isinstance(v, int):
                    ws.write_number(i, j, v, stripe[i % 2])
                else:
                    ws.write_string(i, j, str(v), stripe[i % 2])
        if rows:
            ws.autofilter(1, 0, len(rows) + 1, len(columns) - 1)
        ws.set_landscape()
        ws.fit_to_pages(1, 0)

    leads = job["leads"]
    names = {l["id"]: l["name"] for l in leads}
    states = {"pending": "待复核", "accepted": "已保留", "rejected": "已排除"}
    sheet(
        "调研优先级",
        "名称或来源域 等级 总分 相关性 业务信号 时效 来源 多页面 信号分类 复核 备注 下一步 依据ID".split(),
        [24, 9, 9, 10, 12, 8, 8, 10, 18, 13, 33, 43, 19],
        [
            [
                l["name"],
                l["grade"],
                l["score"],
                *[
                    l["reasons"][k]
                    for k in ["相关性", "业务信号", "时效", "来源", "多页面"]
                ],
                l["lead"]["label"],
                states[l["status"]],
                l["comment"],
                l["lead"]["next"] or "核对主体、发布日期与采购范围",
                l["lead"]["eid"],
            ]
            for l in leads
        ],
    )
    sheet(
        "证据台账",
        "名称或来源域 依据ID 来源类型 发布时间 收录时间 引文 说明 链接 原始URL SHA256".split(),
        [24, 20, 13, 16, 23, 70, 42, 18, 55, 38],
        [
            [
                l["name"],
                e["eid"],
                e["source"],
                e["date"] or "未知",
                e["captured"],
                e["quote"],
                e["note"],
                (e["url"],),
                e["url"],
                e["fingerprint"],
            ]
            for l in leads
            for e in l["evidence"]
        ],
        106,
    )
    sheet(
        "英文草稿",
        ["主体", "状态", "仅供人工修改，未发送", "模型建议核查的问题"],
        [25, 18, 90, 45],
        [
            [
                l["name"],
                states[l["status"]],
                l["draft"],
                (l.get("ai") or {}).get("question", ""),
            ]
            for l in leads
            if l["status"] != "rejected" and not l.get("blocked")
        ],
        195,
    )
    sheet(
        "复核历史",
        ["主体", "版本", "时间 UTC", "状态", "备注"],
        [25, 12, 32, 18, 78],
        [
            [names[r["lead"]], r["rev"], r["stamp"], states[r["status"]], r["comment"]]
            for r in job["history"]
        ],
    )
    sheet(
        "任务信息",
        ["项目", "内容"],
        [28, 100],
        [
            ["任务", job["id"]],
            ["规则", job["version"]],
            ["模式", s["mode"]],
            ["输入", job["inputs"]],
            ["无效", job["invalid"]],
            ["保留证据", job["unique"]],
        ]
        + [["检索计划", q] for q in job["queries"]]
        + [["警告", v] for v in job["warnings"]]
        + [[t["name"], str(t["duration"]) + " ms"] for t in job["trace"]],
        32,
    )
    sheet(
        "核查清单",
        ["研究对象", "核查项", "矛盾引文 ID（正 / 反）", "草稿限制"],
        [24, 36, 55, 24],
        [
            [
                l["name"],
                "、".join(l.get("flags", [])) or "无规则提示",
                " / ".join(" ↔ ".join(pair) for pair in l.get("conflicts", [])),
                "已拦截"
                if l.get("blocked") or l["status"] == "rejected"
                else "人工确认后使用",
            ]
            for l in leads
        ],
    )
    book.close()
    return stream.getvalue()
