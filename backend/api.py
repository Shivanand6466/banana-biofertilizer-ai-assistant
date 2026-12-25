"""FastAPI application entry point for Banana Bio-Fertilizer AI Assistant.

Run locally with:
    uvicorn backend.api:app --host 0.0.0.0 --port 8000 --reload

Designed so the Streamlit frontend and ESP32 devices can share the same SQLite
database today, and a future React frontend can connect directly to this API.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.sensor_routes import router as sensor_router
from database.db import get_db_path, init_db

load_dotenv()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema and default experimental samples on API startup."""
    init_db(seed_demo_if_empty=True)
    yield


app = FastAPI(
    title="Banana Bio-Fertilizer AI Assistant API",
    description=(
        "REST API backend for ESP32 IoT sensor ingestion (pH, DS18B20 temperature, TDS/EC) "
        "and experimental banana waste bio-fertilizer fermentation monitoring."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Restrict in production deployments
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(sensor_router)


@app.get("/", tags=["Health"])
def root() -> dict[str, str]:
    return {
        "service": "Banana Bio-Fertilizer AI Assistant API",
        "status": "running",
        "docs": "/docs",
        "sensor_endpoint": "POST /api/sensor-data",
    }


@app.get("/api/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "database": str(get_db_path().name),
    }
