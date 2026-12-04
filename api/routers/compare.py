import time
from datetime import date

from api.deps import get_ch_client, get_current_user
from fastapi import APIRouter, Depends, HTTPException, Query
from api.logging_utils import log_query
from api.schemas import CompareResponse, TokenData

router = APIRouter()

MAX_SLUGS = 5


@router.get("/compare", response_model=CompareResponse)
def compare_protocols(
    slugs: str = Query(..., description="Слаги через запятую (до 5)"),
    metric: str = Query("tvl", pattern="^(tvl|apr|volume|fees)$"),
    start_date: date = Query(...),
    end_date: date = Query(...),
    user: TokenData = Depends(get_current_user),
):
    started = time.time()
    if start_date > end_date or (end_date - start_date).days > 3660:
        raise HTTPException(status_code=400, detail="Invalid date range (maximum 3660 days)")
    slug_list = [s.strip() for s in slugs.split(",") if s.strip()]
    if not slug_list:
        raise HTTPException(status_code=400, detail="No slugs provided")
    if len(slug_list) > MAX_SLUGS:
        raise HTTPException(status_code=400, detail=f"Max {MAX_SLUGS} slugs allowed")

    params = {
        "slugs": slug_list,
        "metric": metric,
        "start_date": str(start_date),
        "end_date": str(end_date),
    }

    metric_map = {"tvl": 1, "apr": 2, "volume": 3, "fees": 4}
    metric_key = metric_map[metric]

    try:
        ch = get_ch_client()

        # Получаем protocol_key'и для слагов
        p = ch.query(
            "SELECT slug, protocol_key FROM dim_protocol FINAL WHERE slug IN {slugs:Array(String)}",
            parameters={"slugs": slug_list},
        )
        slug_to_key = {row[0]: row[1] for row in p.result_rows}

        missing = set(slug_list) - set(slug_to_key.keys())
        if missing:
            raise HTTPException(status_code=404, detail=f"Not found: {list(missing)}")

        # Запрос всех точек за период
        result = ch.query(
            """
            SELECT date_key, protocol_key, value FROM fct_defi_metrics
            WHERE protocol_key IN {pks:Array(UInt32)}
              AND metric_key = {mk:UInt8}
              AND date_key BETWEEN {start:Date} AND {end:Date}
            ORDER BY date_key
            """,
            parameters={
                "pks": list(slug_to_key.values()),
                "mk": metric_key,
                "start": start_date,
                "end": end_date,
            },
        )

        # Группируем по дате
        dates_set = set()
        data = {s: {} for s in slug_list}
        key_to_slug = {v: k for k, v in slug_to_key.items()}
        for row in result.result_rows:
            d, pk, v = row
            slug = key_to_slug[pk]
            data[slug][d] = float(v)
            dates_set.add(d)

        sorted_dates = sorted(dates_set)
        series = {slug: [data[slug].get(d) for d in sorted_dates] for slug in slug_list}

        return CompareResponse(metric=metric, dates=sorted_dates, series=series)
    finally:
        duration_ms = int((time.time() - started) * 1000)
        log_query(user, "/compare", params, duration_ms)
