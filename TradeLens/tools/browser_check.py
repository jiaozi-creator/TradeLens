"""Run from repo root. pip install playwright && playwright install chromium."""

import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

with tempfile.TemporaryDirectory() as d:
    proc = subprocess.Popen(
        [sys.executable, "main.py"],
        env={**os.environ, "TL_DB": str(Path(d) / "db"), "TL_API_KEY": ""},
    )
    try:
        for _ in range(40):
            if proc.poll() is not None:
                raise RuntimeError("服务启动失败")
            try:
                urllib.request.urlopen("http://127.0.0.1:8765", timeout=0.5).close()
                break
            except OSError:
                time.sleep(0.2)
        with sync_playwright() as pw:
            b = pw.chromium.launch(
                executable_path=os.getenv("CHROME_BIN"), args=["--disable-gpu"]
            )
            p = b.new_page(viewport={"width": 1440, "height": 960})
            p.set_default_timeout(4500)
            errors = []
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.set_viewport_size({"width": 1440, "height": 960})
            p.goto("http://127.0.0.1:8765")
            p.wait_for_selector("#rows tr")
            assert p.locator("#rows tr").count() == 6
            if os.getenv("TL_CAPTURE"):
                p.screenshot(path="docs/workspace.png")
            p.fill("#q", "Audi")
            assert "Audi" in p.inner_text("#detail")
            p.fill("#comment", "核对采购渠道")
            p.select_option("#choice", "accepted")
            p.click("#save")
            p.wait_for_selector(".accepted")
            p.reload()
            p.wait_for_selector(".accepted")
            for ext in ["xlsx", "html"]:
                with p.expect_download() as saved:
                    p.click("#" + ext)
                saved.value.save_as(Path(d) / ("export." + ext))
            p.click("#add")
            p.select_option("#source", "import")
            p.set_input_files("#file", "web/import.json")
            p.click("#go")
            p.wait_for_selector("text=示例工厂（模拟）")
            assert "合并 1 条重复" in p.inner_text(".foot")
            p.goto((Path(d) / "export.html").as_uri())
            p.select_option("#status", "accepted")
            assert "核对采购渠道" in p.text_content("#detail")
            p.set_viewport_size({"width": 390, "height": 844})
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            p.set_viewport_size({"width": 1440, "height": 960})
            p.goto("http://127.0.0.1:8765")
            p.click("#add")
            p.select_option("#source", "case")
            p.click("#go")
            p.wait_for_selector('tr.sel:has-text("Atlas")')
            p.select_option("#choice", "accepted")
            p.click("#save")
            p.wait_for_selector("#alert:visible")
            p.fill("#comment", "根据变更记录安排复查")
            p.click("#save")
            p.wait_for_selector("tr.sel .accepted")
            p.click('[data-act="page:compare"]')
            p.wait_for_selector("#changes .item")
            p.click('[data-act="page:library"]')
            p.fill("#term", "signed")
            p.wait_for_selector('#matches .item:has-text("Atlas")')
            p.click('#matches .item:has-text("Atlas")')
            p.wait_for_selector(".article.focus")
            p.click("#add")
            p.select_option("#source", "archive")
            p.fill("#keyword", "signed")
            p.click("#go")
            p.wait_for_selector('tr.sel:has-text("Atlas")')
            p.click('[data-act="panel:mail"]')
            p.wait_for_selector("text=联系草稿已拦截")
            p.click('[data-act="page:trace"]')
            p.wait_for_selector("text=初查")
            p.click("#add")
            p.select_option("#source", "cloud")
            p.click("#go")
            p.wait_for_selector('tr.sel:has-text("Deutsche Telekom")')
            p.click('[data-act="page:brief"]')
            with p.expect_download() as download:
                p.click('[data-act="md"]')
            assert "Deutsche Telekom" in download.value.path().read_text("utf8")
            p.click("#add")
            p.select_option("#source", "import")
            p.fill("#product", "工业机器人")
            p.set_input_files("#file", "web/import.csv")
            p.click("#go")
            p.wait_for_selector('tr.sel:has-text("Factory Example")')
            print(
                "PASS: conflict guard, comparison, indexed search, source jump, local expansion, trace, cloud, brief download, CSV"
            )
            p.goto(Path("docs/demo.html").resolve().as_uri())
            p.wait_for_selector("#rows tr")
            for w in [2048, 1536, 1366, 1200, 1024, 910, 390]:
                p.set_viewport_size({"width": w, "height": 940})
                assert p.evaluate(
                    "Array.from(document.querySelectorAll('body,header,td,.left,.tools,.decision,aside,.tabs')).every(x=>x.scrollWidth<=x.clientWidth+1)"
                ), w
            assert not errors, errors
            b.close()
            print(
                "PASS: HTTP, search, review persistence, both downloads, JSON import, offline filter, mobile width"
            )
    finally:
        proc.terminate()
        proc.wait()
