import asyncio
import csv
import io
import os
import secrets
import threading
from contextlib import asynccontextmanager
from datetime import date
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import research
from .exports import report, workbook
from .intelligence import ROOT
from .service import Conflict, Missing, Store, run_one, worker


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Row(Strict):
    name: str = Field(default="", max_length=140)
    url: str = Field(max_length=2048)
    quote: str = Field(max_length=1200)
    date: str = Field(default="", max_length=10)
    topic: str = Field(default="", max_length=160)
    site: str = Field(default="", max_length=90)


class Task(Strict):
    market: str = Field(default="德国", min_length=1, max_length=50)
    product: str = Field(default="工业机器人", min_length=1, max_length=80)
    mode: Literal["sample", "cloud", "import", "live", "archive"] = "sample"
    rows: list[Row] = Field(default_factory=list, max_length=1000)
    ai: bool = False
    keyword: str = Field(default="", max_length=120)

    def spec(self):
        if (self.mode == "archive") != bool(self.keyword):
            raise HTTPException(422, "档案调研需要检索词")
        if self.mode == "sample" and (
            self.market != "德国" or self.product != "工业机器人" or self.ai
        ):
            raise HTTPException(422, "回放固定使用德国工业机器人资料，关闭模型")
        if self.mode == "cloud" and (
            self.product != "AI 数据中心" or self.market != "德国" or self.ai
        ):
            raise HTTPException(422, "云基础设施专题参数错误")
        if bool(self.rows) != (self.mode == "import"):
            raise HTTPException(422, "仅导入模式需提供非空 rows")
        if self.mode == "live" and not os.getenv("BRAVE_API_KEY"):
            raise HTTPException(422, "未配置 BRAVE_API_KEY")
        if self.ai and not os.getenv("LLM_API_KEY"):
            raise HTTPException(422, "未配置 LLM_API_KEY")
        return dict(
            **self.model_dump(exclude={"keyword"} if not self.keyword else set()),
            asof="2026-12-22"
            if self.mode in ("sample", "cloud")
            else date.today().isoformat(),
        )


class CSVInput(Strict):
    text: str = Field(max_length=5000000)


class Review(Strict):
    rev: int = Field(ge=0)
    status: Literal["pending", "accepted", "rejected"]
    comment: str = Field(default="", max_length=1000)


def create_app(path=None):
    @asynccontextmanager
    async def lifespan(app):
        store = Store(path or os.getenv("TL_DB") or ROOT / "data/tradelens.db")
        app.state.store = store
        if not store.list():
            store.submit(Task().spec(), "seed-v1")
            run_one(store)
        stop = threading.Event()
        thread = threading.Thread(target=worker, args=(store, stop), daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join(2)

    app = FastAPI(title="TradeLens", version="2.0", lifespan=lifespan)
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["localhost", "127.0.0.1", "testserver", "host.docker.internal"],
    )

    @app.middleware("http")
    async def protect(req, call_next):
        if req.url.path.startswith("/api/"):
            if req.headers.get("origin") not in (None, str(req.base_url).rstrip("/")):
                return JSONResponse({"detail": "禁止跨站请求"}, 403)
            key = os.getenv("TL_API_KEY")
            if key and not secrets.compare_digest(
                key.encode(), req.headers.get("X-TradeLens-Key", "").encode()
            ):
                return JSONResponse({"detail": "需要本地访问密钥"}, 401)
            if req.method == "POST" and not req.headers.get(
                "content-type", ""
            ).startswith("application/json"):
                return JSONResponse({"detail": "需要 JSON"}, 415)
        res = await call_next(req)
        res.headers["Cache-Control"] = "no-store"
        res.headers["X-Frame-Options"] = "DENY"
        res.headers["X-Content-Type-Options"] = "nosniff"
        return res

    @app.exception_handler(Missing)
    async def missing(req, exc):
        return JSONResponse({"detail": "记录不存在"}, 404)

    @app.exception_handler(Conflict)
    async def conflict(req, exc):
        return JSONResponse({"detail": str(exc)}, 409)

    app.mount("/assets", StaticFiles(directory=ROOT / "web"), name="assets")

    @app.get("/")
    def home():
        return FileResponse(ROOT / "web/index.html")

    @app.get("/api/config")
    def config():
        return dict(
            live=bool(os.getenv("BRAVE_API_KEY")), ai=bool(os.getenv("LLM_API_KEY"))
        )

    @app.post("/api/parse-csv")
    def parse_csv(body: CSVInput):
        try:
            reader = csv.DictReader(
                io.StringIO(body.text.lstrip("\ufeff")), strict=True
            )
            fields = reader.fieldnames or []
            if (
                not {"url", "quote"}.issubset(fields)
                or len(fields) != len(set(fields))
                or set(fields) - set(Row.model_fields)
            ):
                raise HTTPException(422, "请按 CSV 示例检查列名")
            rows = []
            for record in reader:
                if len(rows) >= 1000:
                    raise HTTPException(422, "最多 1000 行")
                rows.append(Row.model_validate(record))
            if not rows:
                raise HTTPException(422, "没有记录")
            return {"rows": rows}
        except (csv.Error, ValueError) as e:
            raise HTTPException(422, "CSV 记录格式或长度有误") from e

    @app.get("/api/search")
    def search(q: str):
        if not 1 <= len(q.strip()) <= 120:
            raise HTTPException(422, "关键词长度无效")
        with app.state.store.db() as c:
            return research.lookup(c, q)

    @app.get("/api/jobs/{jid}/compare/{base}")
    def compare(jid: str, base: str):
        a, b = detail(base), detail(jid)
        if a["status"] != "done" or b["status"] != "done":
            raise Conflict("任务未完成")
        try:
            return research.compare(a, b)
        except ValueError as e:
            raise HTTPException(422, str(e))

    @app.get("/api/jobs")
    def tasks():
        return app.state.store.list()

    def submit(task, req):
        key = req.headers.get("Idempotency-Key") or secrets.token_hex(18)
        if len(key) > 128:
            raise HTTPException(422, "请求标识过长")
        return app.state.store.submit(task.spec(), key)

    @app.post("/api/jobs", status_code=202)
    def create(task: Task, req: Request):
        return {"id": submit(task, req)}

    @app.get("/api/jobs/{jid}")
    def detail(jid: str):
        return app.state.store.read(jid)

    @app.post("/api/jobs/{jid}/cancel")
    def cancel(jid: str):
        app.state.store.cancel(jid)
        return detail(jid)

    @app.post("/api/jobs/{jid}/review/{lid}")
    def review(jid: str, lid: str, body: Review):
        return app.state.store.review(jid, lid, **body.model_dump())

    @app.get("/api/jobs/{jid}/export.{ext}")
    def export(jid: str, ext: Literal["xlsx", "html"]):
        job = detail(jid)
        if job["status"] != "done":
            raise Conflict("请等待任务完成")
        payload, kind = (
            (
                workbook(job),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            if ext == "xlsx"
            else (report(job), "text/html")
        )
        return Response(
            payload,
            media_type=kind,
            headers={
                "Content-Disposition": f'attachment; filename="TradeLens-{jid[:8]}.{ext}"'
            },
        )

    @app.post("/api/workflow")
    async def workflow(task: Task, req: Request):
        jid = await asyncio.to_thread(submit, task, req)
        for _ in range(100):
            j = await asyncio.to_thread(detail, jid)
            if j["status"] in ("done", "cancelled", "failed"):
                break
            await asyncio.sleep(0.5)
        return dict(
            id=jid,
            status=j["status"],
            error=j["error"],
            warnings=j.get("warnings", []),
            leads=[
                dict(
                    name=l["name"],
                    grade=l["grade"],
                    score=l["score"],
                    label=l["lead"]["label"],
                    url=l["lead"]["url"],
                    quote=l["lead"]["quote"],
                    review=l["status"],
                    flags=l["flags"],
                    blocked=l["blocked"],
                )
                for l in j.get("leads", [])
            ],
        )

    return app


app = create_app()
