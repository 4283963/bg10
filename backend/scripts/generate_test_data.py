import sys
import os
from datetime import datetime, timedelta
import random

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.models import SensorData, GrowthStage, NutrientConsumption, ValveControl

def generate_test_data(days=7):
    db: Session = SessionLocal()
    
    tanks = ["tank_001", "tank_002", "tank_003", "tank_004"]
    stages = ["seedling", "vegetative", "flowering", "fruiting"]
    
    for i, tank_id in enumerate(tanks):
        existing = db.query(GrowthStage).filter(GrowthStage.tank_id == tank_id).first()
        if not existing:
            stage = GrowthStage(tank_id=tank_id, stage=stages[i])
            db.add(stage)
    
    db.commit()
    
    base_ec = {"seedling": 1.2, "vegetative": 1.8, "flowering": 2.2, "fruiting": 2.5}
    tank_stage = dict(zip(tanks, stages))
    
    end_date = datetime.utcnow()
    start_date = end_date - timedelta(days=days)
    
    current_date = start_date
    while current_date <= end_date:
        for tank_id in tanks:
            for hour in range(0, 24, 2):
                sensor_time = current_date + timedelta(hours=hour)
                
                stage = tank_stage[tank_id]
                ec = base_ec[stage] + random.uniform(-0.3, 0.3)
                level = 60 + random.uniform(0, 30)
                temp = 22 + random.uniform(-3, 6)
                
                sensor = SensorData(
                    tank_id=tank_id,
                    ec_value=round(ec, 2),
                    water_level=round(level, 1),
                    temperature=round(temp, 1),
                    timestamp=sensor_time
                )
                db.add(sensor)
                
                if random.random() < 0.3:
                    water_ml = random.uniform(50, 500)
                    nutrient_ml = random.uniform(10, 100)
                    
                    valve = ValveControl(
                        tank_id=tank_id,
                        valve_type="water" if random.random() < 0.6 else "nutrient",
                        open_duration_ms=int(water_ml * 2),
                        water_amount_ml=round(water_ml, 1),
                        nutrient_amount_ml=round(nutrient_ml, 1),
                        timestamp=sensor_time,
                        executed=True
                    )
                    db.add(valve)
        
        date_str = current_date.strftime("%Y-%m-%d")
        for tank_id in tanks:
            consumption = NutrientConsumption(
                date=date_str,
                tank_id=tank_id,
                water_consumed_ml=round(random.uniform(500, 2500), 1),
                nutrient_consumed_ml=round(random.uniform(50, 300), 1)
            )
            db.add(consumption)
        
        current_date += timedelta(days=1)
    
    db.commit()
    db.close()
    print(f"Generated {days} days of test data for {len(tanks)} tanks")

if __name__ == "__main__":
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 7
    generate_test_data(days)
