import logging
import os

import psycopg2
from api.schemas import TokenData

logger = logging.getLogger(__name__)


def log_query(
    user: TokenData | None, endpoint: str, params: dict, duration_ms: int
) -> None:
    """Пишет запись в таблицу query_log PostgreSQL. Не падает, если БД недоступна."""
    try:
        conn = psycopg2.connect(
            host=os.getenv("POSTGRES_HOST", "postgres"),
            database=os.getenv("POSTGRES_DB", "defi_meta"),
            user=os.getenv("POSTGRES_USER", "defi"),
            password=os.getenv("POSTGRES_PASSWORD", "defi"),
        )
        cur = conn.cursor()
        # Получаем user_id, если пользователь аутентифицирован
        user_id = None
        if user:
            cur.execute(
                "SELECT id FROM api_users WHERE username = %s", (user.username,)
            )
            row = cur.fetchone()
            user_id = row[0] if row else None

        # Обрезаем params до 1000 символов, чтобы не раздувать БД
        params_str = str(params)[:1000]

        cur.execute(
            "INSERT INTO query_log (user_id, endpoint, params, duration_ms) VALUES (%s, %s, %s, %s)",
            (user_id, endpoint, params_str, duration_ms),
        )
        conn.commit()
        cur.close()
        conn.close()
    except Exception as e:
        logger.error(f"Failed to log query: {e}")
