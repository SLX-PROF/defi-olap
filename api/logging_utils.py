import logging
from contextlib import closing
from api.deps import get_pg_conn
from api.schemas import TokenData

logger = logging.getLogger(__name__)


def log_query(user: TokenData | None, endpoint: str, params: dict, duration_ms: int) -> None:
    try:
        with closing(get_pg_conn()) as conn, conn, conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO query_log (user_id, endpoint, params, duration_ms) "
                "VALUES ((SELECT id FROM api_users WHERE username = %s), %s, %s, %s)",
                (user.username if user else None, endpoint[:100], str(params)[:1000], duration_ms),
            )
    except Exception:
        logger.exception("Не удалось записать запрос в журнал")
