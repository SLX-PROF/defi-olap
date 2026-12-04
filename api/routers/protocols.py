import time
from contextlib import closing

from fastapi import APIRouter, Depends, Query

from api.deps import get_ch_client, get_chain_key, get_current_user
from api.logging_utils import log_query
from api.schemas import ProtocolOut, TokenData

router = APIRouter()


@router.get("/chains", summary="Список сетей с данными TVL", dependencies=[Depends(get_current_user)])
def list_chains():
    with closing(get_ch_client()) as ch:
        rows = ch.query(
            "SELECT chain_name FROM dim_chain WHERE chain_key IN "
            "(SELECT DISTINCT chain_key FROM fct_defi_metrics WHERE metric_key = 1) ORDER BY chain_name"
        ).result_rows
    return [row[0] for row in rows]


@router.get("/protocols", response_model=list[ProtocolOut], summary="Список протоколов")
def list_protocols(
    category: str | None = Query(None, description="Категория протокола", max_length=100),
    chain: str | None = Query(None, description="Сеть", max_length=80),
    limit: int = Query(100, ge=1, le=500, description="Максимальное число протоколов"),
    user: TokenData = Depends(get_current_user),
):
    started = time.monotonic()
    params = {"category": category, "chain": chain, "limit": limit}
    try:
        with closing(get_ch_client()) as ch:
            sql = "SELECT protocol_key, slug, name, category FROM dim_protocol FINAL WHERE is_active = 1"
            query_params = {"limit": limit}
            if category:
                sql += " AND category = {category:String}"
                query_params["category"] = category
            if chain:
                sql += " AND protocol_key IN (SELECT DISTINCT protocol_key FROM fct_defi_metrics WHERE metric_key = 1 AND chain_key = {chain:UInt16})"
                query_params["chain"] = get_chain_key(ch, chain)
            sql += " ORDER BY protocol_key LIMIT {limit:UInt32}"
            rows = ch.query(sql, parameters=query_params).result_rows
        return [ProtocolOut(protocol_key=key, slug=slug, name=name, category=category) for key, slug, name, category in rows]
    finally:
        log_query(user, "/protocols", params, int((time.monotonic() - started) * 1000))
