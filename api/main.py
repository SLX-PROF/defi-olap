from api.deps import create_access_token, get_pg_conn, pwd_context
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from api.routers import compare, health, protocols, tvl
from api.schemas import Token

app = FastAPI(title="DeFi OLAP API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router, tags=["System"])

app.include_router(protocols.router, tags=["Data"])
app.include_router(tvl.router, tags=["Data"])
app.include_router(compare.router, tags=["Data"])


@app.get("/")
def root():
    return {"message": "DeFi OLAP API", "docs": "/docs", "health": "/health"}


@app.post("/token", response_model=Token)
def login_for_access_token(form_data: OAuth2PasswordRequestForm = Depends()):
    pg = get_pg_conn()
    cursor = pg.cursor()
    cursor.execute(
        "SELECT username, hashed_password, role FROM api_users WHERE username = %s AND is_active = TRUE",
        (form_data.username,),
    )
    user = cursor.fetchone()
    cursor.close()
    pg.close()

    if not user or not pwd_context.verify(form_data.password, user[1]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = create_access_token(data={"sub": user[0], "role": user[2]})
    return {"access_token": access_token, "token_type": "bearer"}
