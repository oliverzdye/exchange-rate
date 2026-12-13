"""SQLite 存储层：汇率历史、预测记录、预警、报告"""
import sqlite3
import json
import datetime as dt
from . import config


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS rates (
                date TEXT NOT NULL,
                market TEXT NOT NULL,
                rate REAL NOT NULL,
                source TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (date, market)
            );
            CREATE TABLE IF NOT EXISTS predictions (
                created_at TEXT NOT NULL,
                market TEXT NOT NULL,
                horizon TEXT NOT NULL,
                last REAL, median REAL, p10 REAL, p25 REAL, p75 REAL, p90 REAL,
                direction TEXT, confidence REAL, detail TEXT
            );
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                market TEXT NOT NULL,
                op TEXT NOT NULL,             -- above / below
                threshold REAL NOT NULL,
                note TEXT DEFAULT '',
                active INTEGER DEFAULT 1,
                created_at TEXT,
                triggered_at TEXT
            );
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                month TEXT NOT NULL,
                market TEXT NOT NULL DEFAULT 'CNY',
                content TEXT NOT NULL,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS news (
                id TEXT PRIMARY KEY,
                url TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT DEFAULT '',
                source TEXT DEFAULT '',
                published_at TEXT NOT NULL,
                category TEXT DEFAULT '',
                keywords TEXT DEFAULT '[]',
                relevance REAL DEFAULT 0,
                sentiment REAL DEFAULT 0,
                impact REAL DEFAULT 0,
                horizon TEXT DEFAULT '',
                reason TEXT DEFAULT '',
                fetched_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_news_published ON news(published_at DESC);
            """
        )
        report_columns = {row[1] for row in conn.execute("PRAGMA table_info(reports)")}
        if "market" not in report_columns:
            conn.execute("ALTER TABLE reports ADD COLUMN market TEXT NOT NULL DEFAULT 'CNY'")


def clear_demo(market: str):
    """清除某市场的演示数据行（真实数据入库前调用）"""
    with get_conn() as conn:
        conn.execute("DELETE FROM rates WHERE market=? AND source='demo-seed'", (market,))


def upsert_rates(rows):
    """rows: [(date, market, rate, source)]"""
    with get_conn() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO rates (date, market, rate, source) VALUES (?,?,?,?)",
            rows,
        )


def query_rates(market: str, days: int | None = None, source: str | None = None):
    sql = "SELECT date, rate, source FROM rates WHERE market=?"
    params = [market]
    if source is not None:
        sql += " AND source=?"
        params.append(source)
    if days:
        sql += " ORDER BY date DESC LIMIT ?"
        params.append(days)
    else:
        sql += " ORDER BY date"
    with get_conn() as conn:
        rows = [dict(row) for row in conn.execute(sql, params)]
    return rows[::-1] if days else rows


def save_predictions(market: str, payload: dict, source: str | None = None):
    now = dt.datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        conn.execute(
            "DELETE FROM predictions WHERE market=? AND created_at=?",
            (market, now),
        )
        for h, d in payload.items():
            conn.execute(
                """INSERT INTO predictions (created_at, market, horizon, last, median, p10, p25,
                   p75, p90, direction, confidence, detail)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    now, market, h, d["last"], d["end"], d["p10_end"], d["p25"][-1],
                    d["p75"][-1], d["p90_end"], d["direction"], d["confidence"],
                    json.dumps({"models": d.get("models"), "p_up": d.get("p_up"), "source": source}),
                ),
            )


def latest_predictions(market: str):
    with get_conn() as conn:
        cur = conn.execute(
            "SELECT * FROM predictions WHERE market=? ORDER BY created_at DESC LIMIT 10",
            (market,),
        )
        rows = [dict(r) for r in cur.fetchall()]
    if not rows:
        return None, {}
    created = rows[0]["created_at"]
    return created, {r["horizon"]: r for r in rows if r["created_at"] == created}


def prev_predictions(market: str):
    """上一期预测（created_at 第二新的一批），用于「较上期变化」对比"""
    source = config.MARKETS.get(market, {}).get("history_source")
    sql = "SELECT DISTINCT created_at FROM predictions WHERE market=?"
    params = [market]
    if source:
        sql += " AND json_extract(detail, '$.source') = ?"
        params.append(source)
    with get_conn() as conn:
        cur = conn.execute(sql + " ORDER BY created_at DESC LIMIT 2", params)
        batches = [r["created_at"] for r in cur.fetchall()]
    if len(batches) < 2:
        return {}
    prev = batches[1]
    with get_conn() as conn:
        cur = conn.execute(
            "SELECT * FROM predictions WHERE market=? AND created_at=?",
            (market, prev),
        )
        return {r["horizon"]: r for r in [dict(x) for x in cur.fetchall()]}


# ---------- 预警 ----------
def add_alert(market, op, threshold, note=""):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO alerts (market, op, threshold, note, created_at) VALUES (?,?,?,?,?)",
            (market, op, threshold, note, dt.datetime.now().isoformat(timespec="seconds")),
        )


def list_alerts(active_only=False):
    sql = "SELECT * FROM alerts"
    if active_only:
        sql += " WHERE active=1"
    sql += " ORDER BY created_at DESC"
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(sql)]


def delete_alert(alert_id: int):
    with get_conn() as conn:
        conn.execute("DELETE FROM alerts WHERE id=?", (alert_id,))


def mark_triggered(alert_id: int):
    with get_conn() as conn:
        conn.execute(
            "UPDATE alerts SET triggered_at=?, active=0 WHERE id=?",
            (dt.datetime.now().isoformat(timespec="seconds"), alert_id),
        )


# ---------- 报告 ----------
def save_report(month: str, content: str, market: str = "CNY"):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO reports (month, market, content, created_at) VALUES (?,?,?,?)",
            (month, market, content, dt.datetime.now().isoformat(timespec="seconds")),
        )


def latest_report(market: str = "CNY"):
    with get_conn() as conn:
        cur = conn.execute(
            "SELECT * FROM reports WHERE market=? ORDER BY created_at DESC LIMIT 1",
            (market,),
        )
        row = cur.fetchone()
        return dict(row) if row else None


# ---------- 新闻 ----------
def upsert_news(items: list[dict]) -> int:
    """插入新闻（按 id 去重，已存在则更新摘要/情绪等），返回新增条数。"""
    if not items:
        return 0
    now = dt.datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        before = conn.execute("SELECT COUNT(*) FROM news").fetchone()[0]
        conn.executemany(
            """INSERT INTO news (id, url, title, summary, source, published_at,
               category, keywords, relevance, sentiment, impact, horizon, reason, fetched_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET
                 summary=excluded.summary, source=excluded.source, category=excluded.category,
                 keywords=excluded.keywords, relevance=excluded.relevance,
                 sentiment=excluded.sentiment, impact=excluded.impact,
                 horizon=excluded.horizon, reason=excluded.reason,
                 fetched_at=excluded.fetched_at""",
            [
                (i["id"], i["url"], i["title"], i.get("summary", ""), i.get("source", ""),
                 i["published_at"], i.get("category", ""), json.dumps(i.get("keywords", []),
                 ensure_ascii=False), i.get("relevance", 0), i.get("sentiment", 0),
                 i.get("impact", 0), i.get("horizon", ""), i.get("reason", ""), now)
                for i in items
            ],
        )
        after = conn.execute("SELECT COUNT(*) FROM news").fetchone()[0]
    return after - before


def query_news(limit: int = 20, hours: int | None = None, offset: int = 0) -> list[dict]:
    sql = "SELECT * FROM news"
    args: tuple = ()
    if hours:
        cutoff = (dt.datetime.now() - dt.timedelta(hours=hours)).isoformat(timespec="minutes")
        sql += " WHERE published_at >= ?"
        args = (cutoff,)
    sql += " ORDER BY published_at DESC LIMIT ? OFFSET ?"
    args = args + (limit, max(0, int(offset)))
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute(sql, args)]
    for r in rows:
        try:
            r["keywords"] = json.loads(r.get("keywords") or "[]")
        except Exception:
            r["keywords"] = []
    return rows


def count_news(hours: int | None = None) -> int:
    """统计时间窗口内的新闻总数（供分页使用）。"""
    sql = "SELECT COUNT(*) FROM news"
    args: tuple = ()
    if hours:
        cutoff = (dt.datetime.now() - dt.timedelta(hours=hours)).isoformat(timespec="minutes")
        sql += " WHERE published_at >= ?"
        args = (cutoff,)
    with get_conn() as conn:
        return int(conn.execute(sql, args).fetchone()[0])


def prune_news(max_age_days: int = 30) -> int:
    cutoff = (dt.datetime.now() - dt.timedelta(days=max_age_days)).isoformat(timespec="minutes")
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM news WHERE published_at < ?", (cutoff,))
        return cur.rowcount


def news_count() -> int:
    with get_conn() as conn:
        return conn.execute("SELECT COUNT(*) FROM news").fetchone()[0]
