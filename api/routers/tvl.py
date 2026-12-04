import time
from datetime import date

from api.deps import get_ch_client, get_current_user
from fastapi import APIRouter, Depends, HTTPException, Query
from api.logging_utils import log_query
from api.schemas import TokenData, TVLPoint, TVLResponse

router = APIRouter()


@router.get("/tvl/{slug}", response_model=TVLResponse)
def get_tvl(
    slug: str,
    start_date: date = Query(..., description="Начало периода (YYYY-MM-DD)"),
    end_date: date = Query(..., description="Конец периода (YYYY-MM-DD)"),
    granularity: str = Query("day", pattern="^(day|week|month)$"),
    user: TokenData = Depends(get_current_user),
):
    started = time.time()
    if start_date > end_date or (end_date - start_date).days > 3660:
        raise HTTPException(status_code=400, detail="Invalid date range (maximum 3660 days)")
    params = {
        "slug": slug,
        "start_date": str(start_date),
        "end_date": str(end_date),
        "granularity": granularity,
    }

    try:
        ch = get_ch_client()

        # Получаем protocol_key по slug
        p = ch.query(
            "SELECT protocol_key FROM dim_protocol FINAL WHERE slug = {slug:String} LIMIT 1",
            parameters={"slug": slug},
        )
        if not p.result_rows:
            raise HTTPException(status_code=404, detail=f"Protocol '{slug}' not found")
        protocol_key = p.result_rows[0][0]

        # Выбираем таблицу в зависимости от гранулярности
        if granularity == "day":
            sql = """
                SELECT date_key, value FROM fct_defi_metrics
                WHERE protocol_key = {pk:UInt32} AND metric_key = 1
                  AND date_key BETWEEN {start:Date} AND {end:Date}
                ORDER BY date_key
            """
        elif granularity == "week":
            # Используем rollup, но проще для прототипа — агрегировать вручную
            sql = """
                SELECT toStartOfWeek(date_key) AS d, avg(value) AS v
                FROM fct_defi_metrics
                WHERE protocol_key = {pk:UInt32} AND metric_key = 1
                  AND date_key BETWEEN {start:Date} AND {end:Date}
                GROUP BY d ORDER BY d
            """
        else:  # month
            sql = """
                SELECT toStartOfMonth(date_key) AS d, avg(value) AS v
                FROM fct_defi_metrics
                WHERE protocol_key = {pk:UInt32} AND metric_key = 1
                  AND date_key BETWEEN {start:Date} AND {end:Date}
                GROUP BY d ORDER BY d
            """

        result = ch.query(
            sql,
            parameters={"pk": protocol_key, "start": start_date, "end": end_date},
        )
        points = [
            TVLPoint(date=row[0], value=float(row[1])) for row in result.result_rows
        ]
        return TVLResponse(slug=slug, granularity=granularity, points=points)
    finally:
        duration_ms = int((time.time() - started) * 1000)
        log_query(user, f"/tvl/{slug}", params, duration_ms)
