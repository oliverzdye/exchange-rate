"""应用入口：FastAPI + 静态前端 + 后台调度"""
import os
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from . import config, database
from .api.routes import router
from . import services

database.init_db()

app = FastAPI(title="USDCNY 汇率趋势预测", version="2.0")

# 前后端分离部署时，前端（EdgeOne Pages）跨域调用本服务
_origins = [o.strip() for o in config.CORS_ORIGINS.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins or ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)

for sub in ("css", "js", "vendor"):
    app.mount(f"/{sub}", StaticFiles(directory=os.path.join(config.STATIC_DIR, sub)), name=sub)


@app.on_event("startup")
def startup():
    # 调度线程启动即抓数并重算预测；请求侧 ensure_ready 只做陈旧兜底
    services.start_scheduler()
    services.start_news_scheduler()


@app.get("/")
def index():
    return FileResponse(os.path.join(config.STATIC_DIR, "index.html"))


@app.get("/favicon.ico")
@app.get("/favicon.svg")
def favicon():
    return FileResponse(os.path.join(config.STATIC_DIR, "favicon.svg"),
                        media_type="image/svg+xml")


@app.get("/manifest.json")
def manifest():
    return FileResponse(os.path.join(config.STATIC_DIR, "manifest.json"),
                        media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    return FileResponse(os.path.join(config.STATIC_DIR, "sw.js"),
                        media_type="text/javascript")
