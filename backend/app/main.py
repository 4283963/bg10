import threading
import time
import os
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from .database import engine
from .models import Base
from .api import router
from .mqtt_client import MQTTClient

load_dotenv()

Base.metadata.create_all(bind=engine)

mqtt_client = None
mqtt_thread = None

def run_mqtt_client():
    global mqtt_client
    mqtt_client = MQTTClient()
    mqtt_client.start()
    
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        mqtt_client.stop()

@asynccontextmanager
async def lifespan(app: FastAPI):
    global mqtt_thread
    mqtt_thread = threading.Thread(target=run_mqtt_client, daemon=True)
    mqtt_thread.start()
    print("MQTT client thread started")
    
    yield
    
    print("Shutting down...")
    if mqtt_client:
        mqtt_client.stop()

app = FastAPI(
    title="Hydroponics Control System API",
    description="Automated hydroponics control system for indoor plant factory",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router, prefix="/api", tags=["hydroponics"])

@app.get("/")
def root():
    return {
        "message": "Hydroponics Control System API",
        "version": "1.0.0",
        "endpoints": {
            "sensor_data": "/api/sensors/latest",
            "sensor_history": "/api/sensors/{tank_id}/history",
            "growth_stages": "/api/growth-stages",
            "daily_consumption": "/api/consumption/daily",
            "valve_controls": "/api/valve-controls"
        }
    }

@app.get("/health")
def health_check():
    return {"status": "healthy", "mqtt": "running" if mqtt_client else "not started"}
