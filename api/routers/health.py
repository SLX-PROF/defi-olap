import logging
from contextlib import closing
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException

from api.deps import get_ch_client, get_current_user, get_pg_conn

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/health", summary="Состояние баз данных")
def health_check():
    state = {"status": "ok", "clickhouse": "unknown", "postgres": "unknown"}
    try:
        with closing(get_ch_client()) as ch:
            ch.command("SELECT 1")
        state["clickhouse"] = "connected"
    except Exception:
        logger.exception("ClickHouse недоступен")
        state["clickhouse"] = "unavailable"
    try:
        with closing(get_pg_conn()) as pg, pg.cursor() as cursor:
            cursor.execute("SELECT 1")
        state["postgres"] = "connected"
    except Exception:
        logger.exception("PostgreSQL недоступен")
        state["postgres"] = "unavailable"

    if "unavailable" in state.values():
        state["status"] = "degraded"
        raise HTTPException(503, state)
    return state


@router.get("/freshness", summary="Свежесть данных и покрытие показателей", dependencies=[Depends(get_current_user)])
def freshness():
    with closing(get_ch_client()) as ch:
        runs = ch.query("SELECT time, ok, protocol_count, point_count FROM ingestion_runs ORDER BY time DESC, ok ASC LIMIT 1").result_rows
        success = ch.query("SELECT time FROM ingestion_runs WHERE ok = 1 ORDER BY time DESC LIMIT 1").result_rows
        coverage = ch.query(
            "SELECT metric_key, uniqExactIf(protocol_key, chain_key = 0), max(date_key) "
            "FROM fct_defi_metrics GROUP BY metric_key ORDER BY metric_key"
        ).result_rows
    last_success = success[0][0].replace(tzinfo=timezone.utc) if success else None
    last = runs[0] if runs else None
    return {
        "status": "актуально" if last and last[1] and last_success and datetime.now(timezone.utc) - last_success < timedelta(hours=26) else "требует внимания",
        "last_attempt": last[0].replace(tzinfo=timezone.utc) if last else None,
        "last_success": last_success,
        "last_successful_run": bool(last and last[1]),
        "protocols_in_last_run": last[2] if last else 0,
        "points_in_last_run": last[3] if last else 0,
        "coverage": [{"metric": {1: "tvl", 2: "apr", 3: "volume", 4: "fees"}[key], "protocols": count, "latest_date": day} for key, count, day in coverage],
        "apr": "Источник не предоставляет сопоставимый APR по протоколам",
    }
