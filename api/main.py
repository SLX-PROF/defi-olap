import time
from collections import OrderedDict, deque
from contextlib import closing
from threading import Lock

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordRequestForm

from api.deps import create_access_token, get_pg_conn, pwd_context
from api.routers import compare, health, protocols, tvl
from api.schemas import Token

app = FastAPI(title="DeFi OLAP — аналитика", description="История TVL, объёмов и комиссий протоколов DeFi.", version="1.1.0")
app.include_router(health.router, tags=["Система"])
app.include_router(protocols.router, tags=["Данные"])
app.include_router(tvl.router, tags=["Данные"])
app.include_router(compare.router, tags=["Данные"])

attempts_by_ip = OrderedDict()
login_lock = Lock()
validation_messages = {
    "missing": "Обязательное поле",
    "date_from_datetime_parsing": "Укажите дату в формате ГГГГ-ММ-ДД",
    "date_parsing": "Укажите дату в формате ГГГГ-ММ-ДД",
    "int_parsing": "Укажите целое число",
    "greater_than_equal": "Значение меньше допустимого",
    "less_than_equal": "Значение больше допустимого",
    "string_pattern_mismatch": "Значение не входит в список допустимых",
    "string_too_long": "Превышена допустимая длина",
}


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": list(item["loc"]), "type": item["type"], "msg": validation_messages.get(item["type"], "Проверьте значение")}
        for item in error.errors()
    ]})


@app.get("/", summary="О сервисе")
def root():
    return {"message": "Аналитика протоколов DeFi", "docs": "/docs", "health": "/health"}


@app.post("/token", response_model=Token, summary="Войти и получить токен")
def login_for_access_token(request: Request, form_data: OAuth2PasswordRequestForm = Depends()):
    now = time.monotonic()
    ip = request.client.host if request.client else "unknown"
    with login_lock:
        attempts = attempts_by_ip.setdefault(ip, deque())
        attempts_by_ip.move_to_end(ip)
        if len(attempts_by_ip) > 1024:
            attempts_by_ip.popitem(last=False)
        while attempts and attempts[0] <= now - 60:
            attempts.popleft()
        if len(attempts) >= 10:
            raise HTTPException(429, "Слишком много попыток входа. Повторите через минуту", headers={"Retry-After": "60"})
        attempts.append(now)

    with closing(get_pg_conn()) as pg, pg.cursor() as cursor:
        cursor.execute(
            "SELECT username, hashed_password, role FROM api_users WHERE username = %s AND is_active = TRUE",
            (form_data.username,),
        )
        user = cursor.fetchone()

    valid_size = len(form_data.password.encode()) <= 72
    if not user or not valid_size or not pwd_context.verify(form_data.password, user[1]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный логин или пароль",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return {"access_token": create_access_token({"sub": user[0], "role": user[2]}), "token_type": "bearer"}
