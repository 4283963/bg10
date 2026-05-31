import numpy as np
import logging
import json
import random
import string
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from .database import SessionLocal
from .models import (
    NutrientConsumption, 
    NutrientInventory, 
    NutrientFormula,
    LowStockAlert,
    PurchaseOrder,
    GrowthStage
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class InventoryEngine:
    def __init__(self):
        self.LOW_STOCK_THRESHOLD_DAYS = 2
        self.CONSUMPTION_AVERAGE_DAYS = 7
        self.DEFAULT_DAYS_COVERAGE = 30
        self.MIN_PURCHASE_KG = 1.0
        
        self.NUTRIENT_DENSITY = 1.2
        self.A_B_RATIO_DEFAULT = (1.0, 1.0)
        
        self._init_default_formulas()
        self._init_default_inventory()
    
    def _init_default_formulas(self):
        db: Session = SessionLocal()
        try:
            default_formulas = [
                {"stage": "seedling", "a_fertilizer_ratio": 0.5, "b_fertilizer_ratio": 0.5, "ec_target": 1.2},
                {"stage": "vegetative", "a_fertilizer_ratio": 0.6, "b_fertilizer_ratio": 0.4, "ec_target": 1.8},
                {"stage": "flowering", "a_fertilizer_ratio": 0.4, "b_fertilizer_ratio": 0.6, "ec_target": 2.2},
                {"stage": "fruiting", "a_fertilizer_ratio": 0.35, "b_fertilizer_ratio": 0.65, "ec_target": 2.5},
            ]
            
            for formula_data in default_formulas:
                existing = db.query(NutrientFormula).filter(
                    NutrientFormula.stage == formula_data["stage"]
                ).first()
                if not existing:
                    formula = NutrientFormula(**formula_data)
                    db.add(formula)
            
            db.commit()
            logger.info("Default nutrient formulas initialized")
        except Exception as e:
            logger.error(f"Error initializing formulas: {e}")
            db.rollback()
        finally:
            db.close()
    
    def _init_default_inventory(self):
        db: Session = SessionLocal()
        try:
            default_inventory = [
                {"fertilizer_type": "a", "name": "A肥 (氮磷钾为主)", "current_stock_kg": 25.0, "min_stock_kg": 5.0, "unit_price": 45.0},
                {"fertilizer_type": "b", "name": "B肥 (中微量元素)", "current_stock_kg": 25.0, "min_stock_kg": 5.0, "unit_price": 55.0},
            ]
            
            for inv_data in default_inventory:
                existing = db.query(NutrientInventory).filter(
                    NutrientInventory.fertilizer_type == inv_data["fertilizer_type"]
                ).first()
                if not existing:
                    inv = NutrientInventory(**inv_data)
                    db.add(inv)
            
            db.commit()
            logger.info("Default inventory initialized")
        except Exception as e:
            logger.error(f"Error initializing inventory: {e}")
            db.rollback()
        finally:
            db.close()
    
    def calculate_daily_consumption_rate(self, days=7):
        db: Session = SessionLocal()
        try:
            end_date = datetime.utcnow().date()
            start_date = end_date - timedelta(days=days)
            
            data = db.query(NutrientConsumption).filter(
                NutrientConsumption.date >= start_date.isoformat(),
                NutrientConsumption.date <= end_date.isoformat()
            ).all()
            
            if not data:
                return {"a_fertilizer_kg": 0, "b_fertilizer_kg": 0, "total_nutrient_ml": 0}
            
            total_nutrient_ml = sum(d.nutrient_consumed_ml for d in data)
            actual_days = min(days, len(set(d.date for d in data)))
            
            if actual_days == 0:
                return {"a_fertilizer_kg": 0, "b_fertilizer_kg": 0, "total_nutrient_ml": 0}
            
            daily_nutrient_ml = total_nutrient_ml / actual_days
            
            stage_data = db.query(GrowthStage).all()
            if not stage_data:
                a_ratio, b_ratio = self.A_B_RATIO_DEFAULT
            else:
                a_ratios = []
                b_ratios = []
                for s in stage_data:
                    formula = db.query(NutrientFormula).filter(NutrientFormula.stage == s.stage).first()
                    if formula:
                        a_ratios.append(formula.a_fertilizer_ratio)
                        b_ratios.append(formula.b_fertilizer_ratio)
                
                if a_ratios and b_ratios:
                    a_ratio = np.mean(a_ratios)
                    b_ratio = np.mean(b_ratios)
                else:
                    a_ratio, b_ratio = self.A_B_RATIO_DEFAULT
            
            daily_nutrient_kg = (daily_nutrient_ml * self.NUTRIENT_DENSITY) / 1000
            
            daily_a_kg = daily_nutrient_kg * a_ratio
            daily_b_kg = daily_nutrient_kg * b_ratio
            
            return {
                "a_fertilizer_kg": round(daily_a_kg, 4),
                "b_fertilizer_kg": round(daily_b_kg, 4),
                "total_nutrient_ml": round(total_nutrient_ml, 2),
                "average_daily_ml": round(daily_nutrient_ml, 2),
                "a_ratio": round(a_ratio, 3),
                "b_ratio": round(b_ratio, 3)
            }
            
        except Exception as e:
            logger.error(f"Error calculating consumption rate: {e}")
            return {"a_fertilizer_kg": 0, "b_fertilizer_kg": 0, "total_nutrient_ml": 0}
        finally:
            db.close()
    
    def check_inventory_levels(self):
        db: Session = SessionLocal()
        try:
            consumption_rate = self.calculate_daily_consumption_rate(self.CONSUMPTION_AVERAGE_DAYS)
            
            inventory = db.query(NutrientInventory).all()
            
            alerts = []
            for item in inventory:
                if item.fertilizer_type == "a":
                    daily_rate = consumption_rate["a_fertilizer_kg"]
                elif item.fertilizer_type == "b":
                    daily_rate = consumption_rate["b_fertilizer_kg"]
                else:
                    daily_rate = 0
                
                if daily_rate > 0:
                    days_left = item.current_stock_kg / daily_rate
                else:
                    days_left = 999
                
                if days_left <= self.LOW_STOCK_THRESHOLD_DAYS:
                    message = (
                        f"{item.name} 库存不足！当前库存: {item.current_stock_kg:.2f}kg, "
                        f"预计剩余: {days_left:.1f}天, 日消耗: {daily_rate:.4f}kg/天"
                    )
                    
                    existing_alert = db.query(LowStockAlert).filter(
                        LowStockAlert.fertilizer_type == item.fertilizer_type,
                        LowStockAlert.acknowledged == False
                    ).first()
                    
                    if not existing_alert:
                        alert = LowStockAlert(
                            fertilizer_type=item.fertilizer_type,
                            current_stock_kg=item.current_stock_kg,
                            estimated_days_left=round(days_left, 1),
                            daily_consumption_rate_kg=daily_rate,
                            message=message
                        )
                        db.add(alert)
                        db.commit()
                        db.refresh(alert)
                        alerts.append(self._alert_to_dict(alert))
                        logger.warning(f"LOW STOCK ALERT: {message}")
                    else:
                        alerts.append(self._alert_to_dict(existing_alert))
            
            return {
                "alerts": alerts,
                "consumption_rate": consumption_rate,
                "inventory": [self._inv_to_dict(i) for i in inventory]
            }
            
        except Exception as e:
            logger.error(f"Error checking inventory: {e}")
            return {"alerts": [], "consumption_rate": {}, "inventory": []}
        finally:
            db.close()
    
    def generate_purchase_order(self, days_coverage=None, tank_usage=None):
        db: Session = SessionLocal()
        try:
            if days_coverage is None:
                days_coverage = self.DEFAULT_DAYS_COVERAGE
            
            consumption_rate = self.calculate_daily_consumption_rate(self.CONSUMPTION_AVERAGE_DAYS)
            
            tank_details = []
            if not tank_usage:
                tanks = db.query(GrowthStage).all()
                for tank in tanks:
                    formula = db.query(NutrientFormula).filter(
                        NutrientFormula.stage == tank.stage
                    ).first()
                    if formula:
                        tank_details.append({
                            "tank_id": tank.tank_id,
                            "stage": tank.stage,
                            "stage_name": self._get_stage_name(tank.stage),
                            "a_ratio": formula.a_fertilizer_ratio,
                            "b_ratio": formula.b_fertilizer_ratio,
                            "ec_target": formula.ec_target
                        })
            
            daily_a = consumption_rate.get("a_fertilizer_kg", 0)
            daily_b = consumption_rate.get("b_fertilizer_kg", 0)
            
            a_needed = daily_a * days_coverage
            b_needed = daily_b * days_coverage
            
            inventory = db.query(NutrientInventory).all()
            inv_map = {i.fertilizer_type: i for i in inventory}
            
            a_current = inv_map.get("a", NutrientInventory()).current_stock_kg if "a" in inv_map else 0
            b_current = inv_map.get("b", NutrientInventory()).current_stock_kg if "b" in inv_map else 0
            
            a_to_purchase = max(0, a_needed - a_current)
            b_to_purchase = max(0, b_needed - b_current)
            
            a_to_purchase = max(a_to_purchase, self.MIN_PURCHASE_KG) if a_to_purchase > 0 else 0
            b_to_purchase = max(b_to_purchase, self.MIN_PURCHASE_KG) if b_to_purchase > 0 else 0
            
            a_price = inv_map.get("a", NutrientInventory()).unit_price if "a" in inv_map else 45
            b_price = inv_map.get("b", NutrientInventory()).unit_price if "b" in inv_map else 55
            
            estimated_cost = (a_to_purchase * a_price) + (b_to_purchase * b_price)
            
            items_list = []
            if a_to_purchase > 0:
                items_list.append({
                    "type": "A肥",
                    "name": inv_map.get("a", NutrientInventory()).name if "a" in inv_map else "A肥",
                    "quantity_kg": round(a_to_purchase, 2),
                    "unit_price": a_price,
                    "subtotal": round(a_to_purchase * a_price, 2)
                })
            if b_to_purchase > 0:
                items_list.append({
                    "type": "B肥",
                    "name": inv_map.get("b", NutrientInventory()).name if "b" in inv_map else "B肥",
                    "quantity_kg": round(b_to_purchase, 2),
                    "unit_price": b_price,
                    "subtotal": round(b_to_purchase * b_price, 2)
                })
            
            random_suffix = ''.join(random.choices(string.ascii_uppercase + string.digits, k=4))
            timestamp = datetime.utcnow().strftime('%Y%m%d%H%M%S%f')[:-3]
            order_number = f"PO-{timestamp}-{random_suffix}"
            
            purchase_order = PurchaseOrder(
                order_number=order_number,
                a_fertilizer_kg=round(a_to_purchase, 2),
                b_fertilizer_kg=round(b_to_purchase, 2),
                estimated_cost=round(estimated_cost, 2),
                days_coverage=days_coverage,
                generated_for=json.dumps(tank_details, ensure_ascii=False) if tank_details else "all",
                items=json.dumps(items_list, ensure_ascii=False)
            )
            db.add(purchase_order)
            db.commit()
            db.refresh(purchase_order)
            
            return {
                "order_number": order_number,
                "a_fertilizer_kg": round(a_to_purchase, 2),
                "b_fertilizer_kg": round(b_to_purchase, 2),
                "estimated_cost": round(estimated_cost, 2),
                "days_coverage": days_coverage,
                "current_stock": {
                    "a_kg": round(a_current, 2),
                    "b_kg": round(b_current, 2)
                },
                "consumption_rate": {
                    "a_kg_per_day": round(daily_a, 4),
                    "b_kg_per_day": round(daily_b, 4)
                },
                "items": items_list,
                "tank_details": tank_details,
                "summary": self._generate_summary(a_to_purchase, b_to_purchase, estimated_cost, days_coverage)
            }
            
        except Exception as e:
            logger.error(f"Error generating purchase order: {e}", exc_info=True)
            return {"error": str(e)}
        finally:
            db.close()
    
    def _generate_summary(self, a_kg, b_kg, cost, days):
        parts = []
        if a_kg > 0:
            parts.append(f"A肥 {a_kg:.2f}公斤")
        if b_kg > 0:
            parts.append(f"B肥 {b_kg:.2f}公斤")
        
        items_str = "、".join(parts) if parts else "无需采购"
        
        return f"采购单：{items_str}，预计费用 {cost:.2f}元，可满足约 {days} 天使用。"
    
    def _get_stage_name(self, stage):
        names = {
            "seedling": "幼苗期",
            "vegetative": "生长期",
            "flowering": "开花期",
            "fruiting": "结果期"
        }
        return names.get(stage, stage)
    
    def _alert_to_dict(self, alert):
        return {
            "id": alert.id,
            "fertilizer_type": alert.fertilizer_type,
            "current_stock_kg": alert.current_stock_kg,
            "estimated_days_left": alert.estimated_days_left,
            "daily_consumption_rate_kg": alert.daily_consumption_rate_kg,
            "message": alert.message,
            "timestamp": alert.timestamp.isoformat(),
            "acknowledged": alert.acknowledged
        }
    
    def _inv_to_dict(self, inv):
        return {
            "id": inv.id,
            "fertilizer_type": inv.fertilizer_type,
            "name": inv.name,
            "current_stock_kg": inv.current_stock_kg,
            "min_stock_kg": inv.min_stock_kg,
            "unit_price": inv.unit_price,
            "last_updated": inv.last_updated.isoformat()
        }
    
    def acknowledge_alert(self, alert_id):
        db: Session = SessionLocal()
        try:
            alert = db.query(LowStockAlert).filter(LowStockAlert.id == alert_id).first()
            if alert:
                alert.acknowledged = True
                db.commit()
                return {"success": True, "message": "Alert acknowledged"}
            return {"success": False, "message": "Alert not found"}
        except Exception as e:
            logger.error(f"Error acknowledging alert: {e}")
            return {"success": False, "message": str(e)}
        finally:
            db.close()
    
    def update_inventory(self, fertilizer_type, amount_kg, operation="add"):
        db: Session = SessionLocal()
        try:
            inv = db.query(NutrientInventory).filter(
                NutrientInventory.fertilizer_type == fertilizer_type
            ).first()
            
            if not inv:
                return {"success": False, "message": "Inventory item not found"}
            
            if operation == "add":
                inv.current_stock_kg += amount_kg
            elif operation == "subtract":
                inv.current_stock_kg = max(0, inv.current_stock_kg - amount_kg)
            elif operation == "set":
                inv.current_stock_kg = max(0, amount_kg)
            
            db.commit()
            db.refresh(inv)
            
            return {
                "success": True,
                "fertilizer_type": fertilizer_type,
                "current_stock_kg": inv.current_stock_kg
            }
        except Exception as e:
            logger.error(f"Error updating inventory: {e}")
            db.rollback()
            return {"success": False, "message": str(e)}
        finally:
            db.close()
    
    def get_inventory(self):
        db: Session = SessionLocal()
        try:
            items = db.query(NutrientInventory).all()
            return [self._inv_to_dict(i) for i in items]
        finally:
            db.close()
    
    def get_unacknowledged_alerts(self):
        db: Session = SessionLocal()
        try:
            alerts = db.query(LowStockAlert).filter(
                LowStockAlert.acknowledged == False
            ).order_by(LowStockAlert.timestamp.desc()).all()
            return [self._alert_to_dict(a) for a in alerts]
        finally:
            db.close()
