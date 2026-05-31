import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.models import GrowthStage

def init_stages():
    db: Session = SessionLocal()
    
    stages = [
        {"tank_id": "tank_001", "stage": "seedling"},
        {"tank_id": "tank_002", "stage": "vegetative"},
        {"tank_id": "tank_003", "stage": "flowering"},
        {"tank_id": "tank_004", "stage": "fruiting"}
    ]
    
    for s in stages:
        existing = db.query(GrowthStage).filter(GrowthStage.tank_id == s["tank_id"]).first()
        if not existing:
            stage = GrowthStage(tank_id=s["tank_id"], stage=s["stage"])
            db.add(stage)
            print(f"Added: {s['tank_id']} -> {s['stage']}")
        else:
            print(f"Exists: {s['tank_id']} -> {existing.stage}")
    
    db.commit()
    db.close()
    print("Growth stages initialized")

if __name__ == "__main__":
    init_stages()
