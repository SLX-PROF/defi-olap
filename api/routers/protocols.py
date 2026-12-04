import time

from api.deps import get_ch_client, get_current_user
from fastapi import APIRouter, Depends, Query
from api.logging_utils import log_query
from api.schemas import ProtocolOut, TokenData

router = APIRouter()


@router.get("/protocols", response_model=list[ProtocolOut])
def list_protocols(
    category: str | None = Query(None, description="Фильтр по категории"),
    chain: str | None = Query(None, description="Фильтр по сети (пока не реализован)"),
    limit: int = Query(100, ge=1, le=500),
    user: TokenData = Depends(get_current_user),
):
    started = time.time()
    params = {"category": category, "chain": chain, "limit": limit}
    try:
        ch = get_ch_client()

        if chain:
            from fastapi import HTTPException
            raise HTTPException(status_code=400, detail="Chain filtering is not available for aggregate TVL")
        sql = "SELECT protocol_key, slug, name, category FROM dim_protocol FINAL WHERE is_active = 1"
        query_params = {}
        if category:
            sql += " AND category = {category:String}"
            query_params["category"] = category
        sql += " ORDER BY protocol_key LIMIT {limit:UInt32}"
        query_params["limit"] = limit

        result = ch.query(sql, parameters=query_params)
        protocols = [
            ProtocolOut(protocol_key=r[0], slug=r[1], name=r[2], category=r[3])
            for r in result.result_rows
        ]
        return protocols
    finally:
        duration_ms = int((time.time() - started) * 1000)
        log_query(user, "/protocols", params, duration_ms)
