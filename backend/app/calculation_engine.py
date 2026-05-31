import numpy as np
import logging
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from .database import SessionLocal
from .models import GrowthStage, NutrientConsumption, SensorData

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger(__name__)

class CalculationEngine:
    def __init__(self):
        self.OPTIMAL_EC = {
            "seedling": 1.2,
            "vegetative": 1.8,
            "flowering": 2.2,
            "fruiting": 2.5
        }
        
        self.WATER_DEMAND_MATRIX = np.array([
            [0.8, 1.0, 1.2],
            [1.2, 1.5, 1.8],
            [1.5, 2.0, 2.5],
            [2.0, 2.8, 3.5]
        ])
        
        self.EC_DEMAND_MATRIX = np.array([
            [1.0, 1.1, 1.2],
            [1.0, 1.15, 1.3],
            [1.0, 1.2, 1.4],
            [1.0, 1.25, 1.5]
        ])
        
        self.STAGES = ["seedling", "vegetative", "flowering", "fruiting"]
        self.TEMP_BUCKETS = [18, 25, 32]
        self.TARGET_LEVEL = 80.0
        self.EC_TOLERANCE = 0.15
        self.LEVEL_TOLERANCE = 5.0
        
        self.MIN_EC = 0.3
        self.MAX_EC = 5.0
        self.MIN_LEVEL = 5.0
        self.MAX_LEVEL = 100.0
        self.MIN_TEMP = 5.0
        self.MAX_TEMP = 50.0
        
        self.MAX_WATER_PER_CYCLE_ML = 2000.0
        self.MAX_NUTRIENT_PER_CYCLE_ML = 500.0
        self.HISTORY_HOURS = 24
        
        self._last_valid_data = {}
        
    def _validate_sensor_value(self, value, min_val, max_val, field_name):
        if value is None:
            logger.warning(f"[{field_name}] Value is None")
            return False, None
        
        try:
            value = float(value)
        except (TypeError, ValueError):
            logger.warning(f"[{field_name}] Invalid type: {type(value)}")
            return False, None
        
        if np.isnan(value) or np.isinf(value):
            logger.warning(f"[{field_name}] NaN or Inf value detected")
            return False, None
        
        if value < min_val or value > max_val:
            logger.warning(f"[{field_name}] Out of bounds: {value} (range: {min_val}-{max_val})")
            return False, None
        
        return True, value
    
    def _get_growth_stage(self, tank_id):
        try:
            db: Session = SessionLocal()
            stage_record = db.query(GrowthStage).filter(GrowthStage.tank_id == tank_id).first()
            db.close()
            return stage_record.stage if stage_record else "vegetative"
        except Exception as e:
            logger.error(f"Error getting growth stage for {tank_id}: {e}")
            return "vegetative"
    
    def _get_temp_index(self, temperature):
        try:
            for i, threshold in enumerate(self.TEMP_BUCKETS):
                if temperature <= threshold:
                    return i
            return len(self.TEMP_BUCKETS) - 1
        except Exception as e:
            logger.error(f"Error getting temp index: {e}")
            return 1
    
    def _get_historical_average(self, tank_id):
        try:
            db: Session = SessionLocal()
            time_threshold = datetime.utcnow() - timedelta(hours=self.HISTORY_HOURS)
            
            data = db.query(SensorData).filter(
                SensorData.tank_id == tank_id,
                SensorData.timestamp >= time_threshold,
                SensorData.ec_value >= self.MIN_EC,
                SensorData.ec_value <= self.MAX_EC,
                SensorData.water_level >= self.MIN_LEVEL,
                SensorData.water_level <= self.MAX_LEVEL
            ).order_by(SensorData.timestamp.desc()).limit(30).all()
            
            db.close()
            
            if not data:
                if tank_id in self._last_valid_data:
                    return self._last_valid_data[tank_id]
                return None
            
            avg_ec = np.mean([d.ec_value for d in data])
            avg_level = np.mean([d.water_level for d in data])
            avg_temp = np.mean([d.temperature for d in data])
            
            return {
                "ec_value": float(avg_ec),
                "water_level": float(avg_level),
                "temperature": float(avg_temp)
            }
        except Exception as e:
            logger.error(f"Error getting historical average for {tank_id}: {e}")
            if tank_id in self._last_valid_data:
                return self._last_valid_data[tank_id]
            return None
    
    def _save_valid_data(self, tank_id, ec_value, water_level, temperature):
        self._last_valid_data[tank_id] = {
            "ec_value": ec_value,
            "water_level": water_level,
            "temperature": temperature
        }
        if len(self._last_valid_data) > 100:
            oldest = min(self._last_valid_data.keys(), key=lambda k: self._last_valid_data[k].get("timestamp", 0))
            del self._last_valid_data[oldest]
    
    def _safe_matrix_lookup(self, matrix, row_idx, col_idx):
        try:
            row_idx = int(np.clip(row_idx, 0, matrix.shape[0] - 1))
            col_idx = int(np.clip(col_idx, 0, matrix.shape[1] - 1))
            return float(matrix[row_idx, col_idx])
        except Exception as e:
            logger.error(f"Matrix lookup error: {e}")
            return 1.0
    
    def calculate_dosage(self, tank_id, ec_value, water_level, temperature):
        fallback_used = False
        fallback_source = None
        
        ec_valid, ec_clean = self._validate_sensor_value(ec_value, self.MIN_EC, self.MAX_EC, "EC")
        level_valid, level_clean = self._validate_sensor_value(water_level, self.MIN_LEVEL, self.MAX_LEVEL, "Level")
        temp_valid, temp_clean = self._validate_sensor_value(temperature, self.MIN_TEMP, self.MAX_TEMP, "Temp")
        
        if not all([ec_valid, level_valid, temp_valid]):
            logger.warning(f"[{tank_id}] Invalid sensor data detected, attempting fallback...")
            historical = self._get_historical_average(tank_id)
            
            if historical:
                if not ec_valid:
                    ec_clean = historical["ec_value"]
                    fallback_used = True
                    fallback_source = "historical"
                if not level_valid:
                    level_clean = historical["water_level"]
                    fallback_used = True
                    fallback_source = "historical"
                if not temp_valid:
                    temp_clean = historical["temperature"]
                    fallback_used = True
                    fallback_source = "historical"
            else:
                stage = self._get_growth_stage(tank_id)
                default_ec = self.OPTIMAL_EC.get(stage, 1.8)
                
                if not ec_valid:
                    ec_clean = default_ec
                    fallback_used = True
                    fallback_source = "default"
                if not level_valid:
                    level_clean = self.TARGET_LEVEL
                    fallback_used = True
                    fallback_source = "default"
                if not temp_valid:
                    temp_clean = 25.0
                    fallback_used = True
                    fallback_source = "default"
                
                logger.warning(f"[{tank_id}] No historical data, using defaults: EC={ec_clean}, Level={level_clean}, Temp={temp_clean}")
        
        try:
            stage = self._get_growth_stage(tank_id)
            stage_idx = self.STAGES.index(stage) if stage in self.STAGES else 1
            temp_idx = self._get_temp_index(temp_clean)
            
            optimal_ec = self.OPTIMAL_EC.get(stage, 1.8)
            
            water_demand_factor = self._safe_matrix_lookup(
                self.WATER_DEMAND_MATRIX, stage_idx, temp_idx
            )
            ec_demand_factor = self._safe_matrix_lookup(
                self.EC_DEMAND_MATRIX, stage_idx, temp_idx
            )
            
            ec_diff = optimal_ec - ec_clean
            level_diff = self.TARGET_LEVEL - level_clean
            
            needs_adjustment = (
                abs(ec_diff) > self.EC_TOLERANCE or 
                level_diff > self.LEVEL_TOLERANCE
            )
            
            if not needs_adjustment:
                self._save_valid_data(tank_id, ec_clean, level_clean, temp_clean)
                return {
                    "needs_adjustment": False,
                    "water_amount_ml": 0,
                    "nutrient_amount_ml": 0,
                    "current_ec": ec_clean,
                    "optimal_ec": optimal_ec,
                    "current_level": level_clean,
                    "target_level": self.TARGET_LEVEL,
                    "stage": stage,
                    "temperature": temp_clean,
                    "fallback_used": fallback_used,
                    "fallback_source": fallback_source
                }
            
            tank_volume_ml = 10000
            current_volume_ml = (level_clean / 100) * tank_volume_ml
            target_volume_ml = (self.TARGET_LEVEL / 100) * tank_volume_ml
            
            water_to_add_ml = max(0, target_volume_ml - current_volume_ml) * water_demand_factor
            water_to_add_ml = min(water_to_add_ml, self.MAX_WATER_PER_CYCLE_ML)
            
            current_nutrient_mass = ec_clean * current_volume_ml
            target_nutrient_mass = optimal_ec * target_volume_ml * ec_demand_factor
            
            nutrient_concentration = 10.0
            nutrient_to_add_ml = max(0, (target_nutrient_mass - current_nutrient_mass) / nutrient_concentration)
            
            if water_to_add_ml > 0:
                denominator = current_volume_ml + water_to_add_ml
                if denominator > 0:
                    ec_after_water = current_nutrient_mass / denominator
                    if ec_after_water < optimal_ec * 0.9:
                        additional_nutrient = (optimal_ec - ec_after_water) * denominator / nutrient_concentration
                        nutrient_to_add_ml += additional_nutrient
            
            nutrient_to_add_ml = min(nutrient_to_add_ml, self.MAX_NUTRIENT_PER_CYCLE_ML)
            
            if water_to_add_ml <= 0 and nutrient_to_add_ml <= 0:
                needs_adjustment = False
            
            if np.isnan(water_to_add_ml) or np.isinf(water_to_add_ml):
                logger.error(f"[{tank_id}] Invalid water calculation result")
                water_to_add_ml = 0
                needs_adjustment = False
            
            if np.isnan(nutrient_to_add_ml) or np.isinf(nutrient_to_add_ml):
                logger.error(f"[{tank_id}] Invalid nutrient calculation result")
                nutrient_to_add_ml = 0
                needs_adjustment = False
            
            self._save_valid_data(tank_id, ec_clean, level_clean, temp_clean)
            
            if needs_adjustment:
                self._log_consumption(tank_id, water_to_add_ml, nutrient_to_add_ml)
            
            return {
                "needs_adjustment": needs_adjustment,
                "water_amount_ml": round(float(water_to_add_ml), 2),
                "nutrient_amount_ml": round(float(nutrient_to_add_ml), 2),
                "current_ec": ec_clean,
                "optimal_ec": optimal_ec,
                "current_level": level_clean,
                "target_level": self.TARGET_LEVEL,
                "stage": stage,
                "temperature": temp_clean,
                "stage_index": stage_idx,
                "temp_index": temp_idx,
                "fallback_used": fallback_used,
                "fallback_source": fallback_source
            }
            
        except Exception as e:
            logger.error(f"[{tank_id}] Fatal error in dosage calculation: {str(e)}", exc_info=True)
            return {
                "needs_adjustment": False,
                "water_amount_ml": 0,
                "nutrient_amount_ml": 0,
                "current_ec": ec_clean if 'ec_clean' in locals() else 0,
                "optimal_ec": 1.8,
                "current_level": level_clean if 'level_clean' in locals() else 0,
                "target_level": self.TARGET_LEVEL,
                "stage": stage if 'stage' in locals() else "vegetative",
                "temperature": temp_clean if 'temp_clean' in locals() else 25,
                "fallback_used": True,
                "fallback_source": "error_fallback",
                "error": str(e)
            }
    
    def _log_consumption(self, tank_id, water_ml, nutrient_ml):
        try:
            if water_ml <= 0 and nutrient_ml <= 0:
                return
            
            today = datetime.utcnow().strftime("%Y-%m-%d")
            db: Session = SessionLocal()
            
            record = db.query(NutrientConsumption).filter(
                NutrientConsumption.date == today,
                NutrientConsumption.tank_id == tank_id
            ).first()
            
            if record:
                record.water_consumed_ml += float(water_ml)
                record.nutrient_consumed_ml += float(nutrient_ml)
            else:
                new_record = NutrientConsumption(
                    date=today,
                    tank_id=tank_id,
                    water_consumed_ml=float(water_ml),
                    nutrient_consumed_ml=float(nutrient_ml)
                )
                db.add(new_record)
            
            db.commit()
            db.close()
        except Exception as e:
            logger.error(f"Error logging consumption: {e}")
