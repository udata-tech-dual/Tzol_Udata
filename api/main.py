from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from api.routes import credentials, downloads, cfdi, auth, cora, tickets, operador, facturas
import logging
import os

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s"
)

app = FastAPI(
    title="Tzol SAT API",
    description="Módulo de descarga masiva de CFDI desde el SAT",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(facturas.router, prefix="/sat", tags=["Facturas"])
app.include_router(operador.router, prefix="/sat", tags=["Operador"])
app.include_router(tickets.router, prefix="/sat", tags=["Tickets"])
app.include_router(auth.router, prefix="/auth", tags=["Autenticación"])
app.include_router(credentials.router, prefix="/sat", tags=["Credenciales"])
app.include_router(downloads.router, prefix="/sat", tags=["Descargas"])
app.include_router(cfdi.router, prefix="/sat", tags=["CFDI"])
app.include_router(cora.router, prefix="/sat", tags=["Cora"])

if os.path.exists("frontend"):
    app.mount("/static", StaticFiles(directory="frontend"), name="static")

@app.get("/")
def serve_frontend():
    return FileResponse("frontend/index.html")

@app.on_event("startup")
async def startup_event():
    from worker.celery_app import start_worker
    start_worker()
    logging.getLogger(__name__).info("✓ API lista con worker en background")

@app.get("/health")
def health():
    return {"status": "ok", "service": "tzol-sat", "worker": "running"}