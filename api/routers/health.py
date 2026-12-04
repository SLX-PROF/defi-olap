from api.deps import get_ch_client, get_pg_conn
from fastapi import APIRouter, HTTPException

router = APIRouter()


@router.get("/health")
def health_check():
    status_data = {"status": "ok", "clickhouse": "unknown", "postgres": "unknown"}

    try:
        ch = get_ch_client()
        ch.command("SELECT 1")
        status_data["clickhouse"] = "connected"
    except Exception as e:
        status_data["clickhouse"] = f"error: {e!s}"
        status_data["status"] = "degraded"

    try:
        pg = get_pg_conn()
        cursor = pg.cursor()
        cursor.execute("SELECT 1")
        cursor.close()
        pg.close()
        status_data["postgres"] = "connected"
    except Exception as e:
        status_data["postgres"] = f"error: {e!s}"
        status_data["status"] = "degraded"

    if status_data["status"] != "ok":
        raise HTTPException(status_code=503, detail=status_data)

    return status_data
