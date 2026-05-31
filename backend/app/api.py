from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime, timedelta
from pydantic import BaseModel
from .database import get_db
from .models import SensorData, GrowthStage, ValveControl, NutrientConsumption
from .inventory_engine import InventoryEngine

router = APIRouter()

inventory_engine = InventoryEngine()

class GrowthStageCreate(BaseModel):
    tank_id: str
    stage: str

class GrowthStageUpdate(BaseModel):
    stage: str

class InventoryUpdate(BaseModel):
    fertilizer_type: str
    amount_kg: float
    operation: str = "add"

class PurchaseOrderRequest(BaseModel):
    days_coverage: Optional[int] = 30

@router.get("/sensors/latest")
def get_latest_sensor_data(db: Session = Depends(get_db)):
    tank_ids = db.query(SensorData.tank_id).distinct().all()
    tank_ids = [t[0] for t in tank_ids]
    
    result = []
    for tank_id in tank_ids:
        latest = db.query(SensorData).filter(
            SensorData.tank_id == tank_id
        ).order_by(SensorData.timestamp.desc()).first()
        
        if latest:
            result.append({
                "tank_id": tank_id,
                "ec_value": latest.ec_value,
                "water_level": latest.water_level,
                "temperature": latest.temperature,
                "timestamp": latest.timestamp.isoformat()
            })
    
    return result

@router.get("/sensors/{tank_id}/history")
def get_sensor_history(
    tank_id: str, 
    hours: int = 24, 
    db: Session = Depends(get_db)
):
    time_threshold = datetime.utcnow() - timedelta(hours=hours)
    data = db.query(SensorData).filter(
        SensorData.tank_id == tank_id,
        SensorData.timestamp >= time_threshold
    ).order_by(SensorData.timestamp).all()
    
    return [
        {
            "timestamp": d.timestamp.isoformat(),
            "ec_value": d.ec_value,
            "water_level": d.water_level,
            "temperature": d.temperature
        }
        for d in data
    ]

@router.get("/growth-stages")
def get_all_growth_stages(db: Session = Depends(get_db)):
    stages = db.query(GrowthStage).all()
    return [
        {
            "tank_id": s.tank_id,
            "stage": s.stage,
            "start_date": s.start_date.isoformat()
        }
        for s in stages
    ]

@router.post("/growth-stages")
def create_growth_stage(growth: GrowthStageCreate, db: Session = Depends(get_db)):
    existing = db.query(GrowthStage).filter(GrowthStage.tank_id == growth.tank_id).first()
    if existing:
        raise HTTPException(status_code=400, detail="Growth stage already exists for this tank")
    
    stage = GrowthStage(tank_id=growth.tank_id, stage=growth.stage)
    db.add(stage)
    db.commit()
    db.refresh(stage)
    return {"tank_id": stage.tank_id, "stage": stage.stage}

@router.put("/growth-stages/{tank_id}")
def update_growth_stage(tank_id: str, growth: GrowthStageUpdate, db: Session = Depends(get_db)):
    stage = db.query(GrowthStage).filter(GrowthStage.tank_id == tank_id).first()
    if not stage:
        stage = GrowthStage(tank_id=tank_id, stage=growth.stage)
        db.add(stage)
    else:
        stage.stage = growth.stage
    db.commit()
    return {"tank_id": tank_id, "stage": stage.stage}

@router.get("/consumption/daily")
def get_daily_consumption(
    days: int = 7, 
    tank_id: Optional[str] = None, 
    db: Session = Depends(get_db)
):
    end_date = datetime.utcnow().date()
    start_date = end_date - timedelta(days=days)
    
    query = db.query(NutrientConsumption).filter(
        NutrientConsumption.date >= start_date.isoformat(),
        NutrientConsumption.date <= end_date.isoformat()
    )
    
    if tank_id:
        query = query.filter(NutrientConsumption.tank_id == tank_id)
    
    data = query.order_by(NutrientConsumption.date).all()
    
    result = {}
    for d in data:
        date = d.date
        if date not in result:
            result[date] = {
                "date": date,
                "water_consumed_ml": 0,
                "nutrient_consumed_ml": 0,
                "tanks": {}
            }
        result[date]["water_consumed_ml"] += d.water_consumed_ml
        result[date]["nutrient_consumed_ml"] += d.nutrient_consumed_ml
        result[date]["tanks"][d.tank_id] = {
            "water_consumed_ml": d.water_consumed_ml,
            "nutrient_consumed_ml": d.nutrient_consumed_ml
        }
    
    return list(result.values())

@router.get("/valve-controls")
def get_valve_controls(
    limit: int = 50, 
    tank_id: Optional[str] = None, 
    db: Session = Depends(get_db)
):
    query = db.query(ValveControl)
    if tank_id:
        query = query.filter(ValveControl.tank_id == tank_id)
    controls = query.order_by(ValveControl.timestamp.desc()).limit(limit).all()
    
    return [
        {
            "tank_id": c.tank_id,
            "valve_type": c.valve_type,
            "open_duration_ms": c.open_duration_ms,
            "water_amount_ml": c.water_amount_ml,
            "nutrient_amount_ml": c.nutrient_amount_ml,
            "timestamp": c.timestamp.isoformat(),
            "executed": c.executed
        }
        for c in controls
    ]

@router.get("/inventory")
def get_inventory():
    return inventory_engine.get_inventory()

@router.post("/inventory/update")
def update_inventory(update: InventoryUpdate):
    result = inventory_engine.update_inventory(
        update.fertilizer_type, 
        update.amount_kg, 
        update.operation
    )
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("message", "Update failed"))
    return result

@router.get("/inventory/check")
def check_inventory_levels():
    return inventory_engine.check_inventory_levels()

@router.get("/inventory/consumption-rate")
def get_consumption_rate(days: int = 7):
    return inventory_engine.calculate_daily_consumption_rate(days)

@router.get("/alerts")
def get_alerts(acknowledged: Optional[bool] = None):
    if acknowledged is None or not acknowledged:
        return inventory_engine.get_unacknowledged_alerts()
    else:
        db: Session = next(get_db())
        from .models import LowStockAlert
        alerts = db.query(LowStockAlert).order_by(LowStockAlert.timestamp.desc()).all()
        return [
            {
                "id": a.id,
                "fertilizer_type": a.fertilizer_type,
                "current_stock_kg": a.current_stock_kg,
                "estimated_days_left": a.estimated_days_left,
                "daily_consumption_rate_kg": a.daily_consumption_rate_kg,
                "message": a.message,
                "timestamp": a.timestamp.isoformat(),
                "acknowledged": a.acknowledged
            }
            for a in alerts
        ]

@router.post("/alerts/{alert_id}/acknowledge")
def acknowledge_alert(alert_id: int):
    result = inventory_engine.acknowledge_alert(alert_id)
    if not result.get("success"):
        raise HTTPException(status_code=404, detail=result.get("message", "Alert not found"))
    return result

@router.get("/purchase-orders")
def get_purchase_orders(limit: int = 20):
    db: Session = next(get_db())
    from .models import PurchaseOrder
    orders = db.query(PurchaseOrder).order_by(PurchaseOrder.created_at.desc()).limit(limit).all()
    return [
        {
            "id": o.id,
            "order_number": o.order_number,
            "a_fertilizer_kg": o.a_fertilizer_kg,
            "b_fertilizer_kg": o.b_fertilizer_kg,
            "estimated_cost": o.estimated_cost,
            "days_coverage": o.days_coverage,
            "created_at": o.created_at.isoformat(),
            "status": o.status
        }
        for o in orders
    ]

@router.post("/purchase-orders/generate")
def generate_purchase_order(request: PurchaseOrderRequest):
    result = inventory_engine.generate_purchase_order(request.days_coverage)
    if "error" in result:
        raise HTTPException(status_code=500, detail=result["error"])
    return result

@router.get("/purchase-orders/{order_number}")
def get_purchase_order_detail(order_number: str):
    db: Session = next(get_db())
    from .models import PurchaseOrder
    order = db.query(PurchaseOrder).filter(PurchaseOrder.order_number == order_number).first()
    if not order:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    
    import json
    return {
        "id": order.id,
        "order_number": order.order_number,
        "a_fertilizer_kg": order.a_fertilizer_kg,
        "b_fertilizer_kg": order.b_fertilizer_kg,
        "estimated_cost": order.estimated_cost,
        "days_coverage": order.days_coverage,
        "items": json.loads(order.items) if order.items else [],
        "tank_details": json.loads(order.generated_for) if order.generated_for and order.generated_for != "all" else [],
        "created_at": order.created_at.isoformat(),
        "status": order.status
    }

@router.put("/purchase-orders/{order_number}/status")
def update_purchase_order_status(order_number: str, status: str):
    db: Session = next(get_db())
    from .models import PurchaseOrder
    order = db.query(PurchaseOrder).filter(PurchaseOrder.order_number == order_number).first()
    if not order:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    
    order.status = status
    db.commit()
    
    if status == "completed":
        if order.a_fertilizer_kg > 0:
            inventory_engine.update_inventory("a", order.a_fertilizer_kg, "add")
        if order.b_fertilizer_kg > 0:
            inventory_engine.update_inventory("b", order.b_fertilizer_kg, "add")
    
    return {"success": True, "message": f"Order status updated to {status}"}
