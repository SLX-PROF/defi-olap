import time
from contextlib import closing
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from api.deps import get_ch_client, get_chain_key, get_current_user
from api.logging_utils import log_query
from api.schemas import TokenData, TVLPoint, TVLResponse

router = APIRouter()


@router.get("/tvl/{slug}", response_model=TVLResponse, summary="История TVL протокола")
def get_tvl(
    slug: str = Path(..., max_length=100, description="Идентификатор протокола"),
    start_date: date = Query(..., description="Начало периода"),
    end_date: date = Query(..., description="Конец периода"),
    granularity: str = Query("day", pattern="^(day|week|month)$", description="День, неделя или месяц"),
    chain: str | None = Query(None, description="Сеть. По умолчанию общий TVL", max_length=80),
    user: TokenData = Depends(get_current_user),
):
    started = time.monotonic()
    if start_date > end_date or (end_date - start_date).days > 3660:
        raise HTTPException(400, "Недопустимый период. Максимум 3660 дней")
    params = {"slug": slug, "start_date": start_date, "end_date": end_date, "granularity": granularity, "chain": chain}
    try:
        with closing(get_ch_client()) as ch:
            protocol = ch.query(
                "SELECT protocol_key FROM dim_protocol FINAL WHERE slug = {slug:String} LIMIT 1",
                parameters={"slug": slug},
            ).result_rows
            if not protocol:
                raise HTTPException(404, f"Протокол {slug} не найден")
            select = {
                "day": ("date_key", "value", ""),
                "week": ("toStartOfWeek(date_key, 1)", "avg(value)", "GROUP BY d"),
                "month": ("toStartOfMonth(date_key)", "avg(value)", "GROUP BY d"),
            }
            day, value, grouping = select[granularity]
            sql = (
                f"SELECT {day} AS d, {value} FROM fct_defi_metrics "
                "WHERE protocol_key = {pk:UInt32} AND metric_key = 1 AND chain_key = {chain:UInt16} "
                "AND date_key BETWEEN {start:Date} AND {end:Date} "
                f"{grouping} ORDER BY d"
            )
            rows = ch.query(sql, parameters={"pk": protocol[0][0], "chain": get_chain_key(ch, chain), "start": start_date, "end": end_date}).result_rows
        return TVLResponse(slug=slug, granularity=granularity, points=[TVLPoint(date=day, value=value) for day, value in rows])
    finally:
        log_query(user, "/tvl/{slug}", params, int((time.monotonic() - started) * 1000))
