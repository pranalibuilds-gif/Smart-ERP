from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.auth import router as auth_router
from app.api.v1.audit import router as audit_router
from app.api.v1.banking import router as banking_router
from app.api.v1.members import router as members_router
from app.api.v1.sales_documents import router as sales_documents_router
from app.api.v1.companies import router as companies_router
from app.api.v1.exports import router as exports_router
from app.api.v1.inventory import router as inventory_router
from app.api.v1.masters import router as masters_router
from app.api.v1.reports import router as reports_router
from app.api.v1.recurring import router as recurring_router
from app.api.v1.search import router as search_router
from app.api.v1.vouchers import router as vouchers_router
from app.core.database import SessionLocal
from app.core.config import settings
from app.core.exceptions import AppError

app = FastAPI(title="SmartERP API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in settings.cors_origins.split(",")
        if origin.strip()
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Company-ID"],
)


@app.exception_handler(AppError)
async def app_error_handler(_request, exc: AppError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_request, exc: RequestValidationError):
    errors = [
        {
            "loc": error.get("loc", ()),
            "msg": error.get("msg", "Invalid value"),
            "type": error.get("type", "value_error"),
        }
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content=jsonable_encoder({"detail": errors}),
    )


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(_request, exc: StarletteHTTPException):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.get("/health")
def health() -> dict[str, str]:
    with SessionLocal() as session:
        session.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}


app.include_router(auth_router, prefix="/api/v1")
app.include_router(companies_router, prefix="/api/v1")
app.include_router(members_router, prefix="/api/v1")
app.include_router(audit_router, prefix="/api/v1")
app.include_router(masters_router, prefix="/api/v1")
app.include_router(inventory_router, prefix="/api/v1")
app.include_router(vouchers_router, prefix="/api/v1")
app.include_router(reports_router, prefix="/api/v1")
app.include_router(exports_router, prefix="/api/v1")
app.include_router(banking_router, prefix="/api/v1")
app.include_router(sales_documents_router, prefix="/api/v1")
app.include_router(recurring_router, prefix="/api/v1")
app.include_router(search_router, prefix="/api/v1")
