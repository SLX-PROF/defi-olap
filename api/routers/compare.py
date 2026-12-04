import time
from contextlib import closing
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query

from api.deps import get_ch_client, get_chain_key, get_current_user
from api.logging_utils import log_query
from api.schemas import CompareResponse, TokenData

router = APIRouter()


@router.get("/compare", response_model=CompareResponse, summary="Сравнить протоколы")
def compare_protocols(
    slugs: str = Query(..., description="До пяти идентификаторов протоколов через запятую", max_length=500),
    metric: str = Query("tvl", pattern="^(tvl|apr|volume|fees)$", description="TVL, объём торгов или комиссии"),
    start_date: date = Query(..., description="Начало периода"),
    end_date: date = Query(..., description="Конец периода"),
    chain: str | None = Query(None, description="Сеть для TVL", max_length=80),
    user: TokenData = Depends(get_current_user),
):
    started = time.monotonic()
    if start_date > end_date or (end_date - start_date).days > 3660:
        raise HTTPException(400, "Недопустимый период. Максимум 3660 дней")
    slug_list = list(dict.fromkeys(s.strip() for s in slugs.split(",") if s.strip()))
    if not 1 <= len(slug_list) <= 5:
        raise HTTPException(400, "Укажите от одного до пяти протоколов")
    if metric == "apr":
        raise HTTPException(422, "Сопоставимый APR по протоколам недоступен")
    if chain and metric != "tvl":
        raise HTTPException(422, "Разбивка по сетям доступна для TVL")

    params = {"slugs": slug_list, "metric": metric, "start_date": start_date, "end_date": end_date, "chain": chain}
    try:
        with closing(get_ch_client()) as ch:
            result = ch.query(
                "SELECT slug, protocol_key FROM dim_protocol FINAL WHERE slug IN {slugs:Array(String)}",
                parameters={"slugs": slug_list},
            )
            slug_to_key = dict(result.result_rows)
            missing = sorted(set(slug_list) - slug_to_key.keys())
            if missing:
                raise HTTPException(404, f"Протоколы не найдены: {', '.join(missing)}")
            rows = ch.query(
                """
                SELECT date_key, protocol_key, value FROM fct_defi_metrics
                WHERE protocol_key IN {pks:Array(UInt32)}
                  AND metric_key = {metric:UInt8} AND chain_key = {chain:UInt16}
                  AND date_key BETWEEN {start:Date} AND {end:Date}
                ORDER BY date_key
                """,
                parameters={
                    "pks": list(slug_to_key.values()), "metric": {"tvl": 1, "volume": 3, "fees": 4}[metric],
                    "chain": get_chain_key(ch, chain), "start": start_date, "end": end_date,
                },
            ).result_rows
        keys = {key: slug for slug, key in slug_to_key.items()}
        data = {slug: {} for slug in slug_list}
        for day, key, value in rows:
            data[keys[key]][day] = value
        dates = sorted({row[0] for row in rows})
        return CompareResponse(metric=metric, dates=dates, series={
            slug: [data[slug].get(day) for day in dates] for slug in slug_list
        })
    finally:
        log_query(user, "/compare", params, int((time.monotonic() - started) * 1000))
