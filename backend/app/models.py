from sqlalchemy import Column, Integer, Float, String, DateTime, Boolean
from sqlalchemy.ext.declarative import declarative_base
from datetime import datetime

Base = declarative_base()

class SensorData(Base):
    __tablename__ = "sensor_data"
    
    id = Column(Integer, primary_key=True, index=True)
    tank_id = Column(String, index=True)
    ec_value = Column(Float)
    water_level = Column(Float)
    temperature = Column(Float)
    timestamp = Column(DateTime, default=datetime.utcnow)

class GrowthStage(Base):
    __tablename__ = "growth_stages"
    
    id = Column(Integer, primary_key=True, index=True)
    tank_id = Column(String, unique=True, index=True)
    stage = Column(String)
    start_date = Column(DateTime, default=datetime.utcnow)

class ValveControl(Base):
    __tablename__ = "valve_controls"
    
    id = Column(Integer, primary_key=True, index=True)
    tank_id = Column(String, index=True)
    valve_type = Column(String)
    open_duration_ms = Column(Integer)
    water_amount_ml = Column(Float)
    nutrient_amount_ml = Column(Float)
    timestamp = Column(DateTime, default=datetime.utcnow)
    executed = Column(Boolean, default=False)

class NutrientConsumption(Base):
    __tablename__ = "nutrient_consumption"
    
    id = Column(Integer, primary_key=True, index=True)
    date = Column(String, index=True)
    tank_id = Column(String, index=True)
    water_consumed_ml = Column(Float, default=0)
    nutrient_consumed_ml = Column(Float, default=0)

class NutrientFormula(Base):
    __tablename__ = "nutrient_formulas"
    
    id = Column(Integer, primary_key=True, index=True)
    stage = Column(String, unique=True, index=True)
    a_fertilizer_ratio = Column(Float)
    b_fertilizer_ratio = Column(Float)
    ec_target = Column(Float)
    concentration = Column(Float, default=10.0)

class NutrientInventory(Base):
    __tablename__ = "nutrient_inventory"
    
    id = Column(Integer, primary_key=True, index=True)
    fertilizer_type = Column(String, unique=True, index=True)
    name = Column(String)
    current_stock_kg = Column(Float, default=0)
    min_stock_kg = Column(Float, default=5.0)
    unit_price = Column(Float, default=0)
    last_updated = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class LowStockAlert(Base):
    __tablename__ = "low_stock_alerts"
    
    id = Column(Integer, primary_key=True, index=True)
    fertilizer_type = Column(String, index=True)
    current_stock_kg = Column(Float)
    estimated_days_left = Column(Float)
    daily_consumption_rate_kg = Column(Float)
    message = Column(String)
    timestamp = Column(DateTime, default=datetime.utcnow)
    acknowledged = Column(Boolean, default=False)

class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    
    id = Column(Integer, primary_key=True, index=True)
    order_number = Column(String, unique=True, index=True)
    a_fertilizer_kg = Column(Float, default=0)
    b_fertilizer_kg = Column(Float, default=0)
    estimated_cost = Column(Float, default=0)
    days_coverage = Column(Integer, default=30)
    generated_for = Column(String)
    items = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)
    status = Column(String, default="pending")
