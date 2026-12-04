import os
from datetime import datetime, timedelta, timezone

import clickhouse_connect
import jwt
import psycopg2
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from passlib.context import CryptContext
from api.schemas import TokenData

SECRET_KEY = os.environ["JWT_SECRET"]
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token", description="Вход по логину и паролю", auto_error=False)


# --- Подключение к БД ---
def get_ch_client():
    return clickhouse_connect.get_client(
        host=os.getenv("CLICKHOUSE_HOST", "clickhouse"),
        port=int(os.getenv("CLICKHOUSE_PORT", 8123)),
        username=os.getenv("CLICKHOUSE_USER", "default"),
        password=os.getenv("CLICKHOUSE_PASSWORD", "clickhouse"),
        connect_timeout=3,
        send_receive_timeout=15,
        settings={"max_execution_time": 10},
    )


def get_pg_conn():
    return psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "postgres"),
        database=os.getenv("POSTGRES_DB", "defi_meta"),
        user=os.getenv("POSTGRES_USER", "defi"),
        password=os.getenv("POSTGRES_PASSWORD", "defi"),
        connect_timeout=3,
        options="-c statement_timeout=5000",
    )


def get_chain_key(ch, chain: str | None) -> int:
    if not chain:
        return 0
    rows = ch.query(
        "SELECT chain_key FROM dim_chain WHERE lowerUTF8(chain_name) = lowerUTF8({chain:String}) LIMIT 1",
        parameters={"chain": chain},
    ).result_rows
    if not rows:
        raise HTTPException(404, "Сеть не найдена. Список доступных сетей — /chains")
    return rows[0][0]


# --- JWT Авторизация ---
def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(token: str | None = Depends(oauth2_scheme)) -> TokenData:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Войдите в систему или обновите токен доступа",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if token is None:
        raise credentials_exception
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
        pg = get_pg_conn()
        try:
            with pg.cursor() as cursor:
                cursor.execute("SELECT role FROM api_users WHERE username = %s AND is_active = TRUE", (username,))
                active_user = cursor.fetchone()
            if active_user is None:
                raise credentials_exception
            role = active_user[0]
        finally:
            pg.close()
        return TokenData(username=username, role=role)
    except jwt.PyJWTError:
        raise credentials_exception


def require_role(required_roles: list[str]):
    def role_checker(user: TokenData = Depends(get_current_user)):
        if user.role not in required_roles:
            raise HTTPException(status_code=403, detail="Недостаточно прав")
        return user

    return role_checker
