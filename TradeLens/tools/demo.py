"""Run from project root using python -m tools.demo."""

import json
import tempfile
import time
from pathlib import Path

from tradelens.api import Task
from tradelens.exports import report, workbook
from tradelens.service import Store, run_one


def main():
    with tempfile.TemporaryDirectory() as d:
        store = Store(Path(d) / "db")
        jid = store.submit(Task().spec(), "sample")
        run_one(store)
        job = store.read(jid)
        assert job["unique"] == 8 and len(job["leads"]) == 6
        extras = []
        for task, alias in [
            (Task(mode="cloud", product="AI 数据中心"), "德国 · AI 数据中心"),
            (
                Task(
                    mode="import",
                    rows=json.loads(Path("examples/conflict.json").read_text("utf-8")),
                ),
                "矛盾引文练习 · 模拟",
            ),
        ]:
            extra = store.submit(task.spec(), alias)
            run_one(store)
            item = store.read(extra)
            assert item["status"] == "done"
            item["spec"]["alias"] = alias
            extras.append(item)
        demo = report(job).replace(
            "window.SAMPLE=",
            "window.EXTRAS="
            + json.dumps(extras, ensure_ascii=False).replace("<", r"\u003c")
            + ";window.SAMPLE=",
            1,
        )
        Path("docs/demo.html").write_text(demo, encoding="utf-8")
        Path("docs/TradeLens.xlsx").write_bytes(workbook(job))
        rows = [
            dict(
                name=f"Factory {i % 200}",
                url=f"https://plant{i % 200}.example.org/news/{i % 400}",
                quote=f"We are testing industrial robots at line {i % 400}.",
            )
            for i in range(1000)
        ]
        start = time.perf_counter()
        task = Task(mode="import", rows=rows).spec()
        jid = store.submit(task, "bench")
        run_one(store)
        j = store.read(jid)
        elapsed = time.perf_counter() - start
        assert (j["inputs"], j["unique"], len(j["leads"])) == (1000, 400, 200)
        print(
            f"Local synthetic data | 1000 rows | 400 unique | 200 domains | submit + run + read: {elapsed:.3f}s"
        )


if __name__ == "__main__":
    main()
