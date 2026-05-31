import json
import time
import logging
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from .database import SessionLocal
from .models import ValveControl

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger(__name__)

class ValveController:
    def __init__(self, mqtt_client, control_topic):
        self.mqtt_client = mqtt_client
        self.control_topic = control_topic
        
        self.WATER_FLOW_RATE_ML_PER_MS = 0.5
        self.NUTRIENT_FLOW_RATE_ML_PER_MS = 0.2
        
        self.MAX_WATER_DURATION_MS = 10000
        self.MAX_NUTRIENT_DURATION_MS = 5000
        self.MIN_DURATION_MS = 10
        
        self.MAX_COMMANDS_PER_MINUTE = 5
        self._command_history = {}
        
        self._valve_state = {}
    
    def _cleanup_command_history(self):
        cutoff_time = datetime.utcnow() - timedelta(minutes=1)
        for tank_id in list(self._command_history.keys()):
            self._command_history[tank_id] = [
                t for t in self._command_history[tank_id] 
                if t > cutoff_time
            ]
            if not self._command_history[tank_id]:
                del self._command_history[tank_id]
    
    def _check_rate_limit(self, tank_id):
        self._cleanup_command_history()
        
        if tank_id not in self._command_history:
            self._command_history[tank_id] = []
        
        if len(self._command_history[tank_id]) >= self.MAX_COMMANDS_PER_MINUTE:
            logger.warning(f"Rate limit exceeded for {tank_id}")
            return False
        
        self._command_history[tank_id].append(datetime.utcnow())
        return True
    
    def calculate_open_duration_ms(self, amount_ml, flow_rate_ml_per_ms, max_duration_ms):
        try:
            if amount_ml is None:
                logger.warning("Amount is None")
                return 0
            
            amount_ml = float(amount_ml)
            
            if amount_ml <= 0:
                return 0
            
            if flow_rate_ml_per_ms <= 0:
                logger.error("Invalid flow rate")
                return 0
            
            duration = amount_ml / flow_rate_ml_per_ms
            
            if duration < self.MIN_DURATION_MS:
                return 0
            
            duration = int(round(duration))
            duration = min(duration, max_duration_ms)
            
            return duration
            
        except (TypeError, ValueError) as e:
            logger.error(f"Error calculating duration: {e}")
            return 0
    
    def _validate_calculation_result(self, calculation_result):
        try:
            if not isinstance(calculation_result, dict):
                logger.error("Calculation result is not a dict")
                return False, 0, 0
            
            water_ml = calculation_result.get("water_amount_ml", 0)
            nutrient_ml = calculation_result.get("nutrient_amount_ml", 0)
            
            if water_ml is None or water_ml < 0:
                logger.warning(f"Invalid water amount: {water_ml}")
                water_ml = 0
            
            if nutrient_ml is None or nutrient_ml < 0:
                logger.warning(f"Invalid nutrient amount: {nutrient_ml}")
                nutrient_ml = 0
            
            try:
                water_ml = float(water_ml)
                nutrient_ml = float(nutrient_ml)
            except (TypeError, ValueError):
                logger.error("Failed to convert amounts to float")
                return False, 0, 0
            
            return True, water_ml, nutrient_ml
            
        except Exception as e:
            logger.error(f"Validation error: {e}")
            return False, 0, 0
    
    def _send_close_command(self, tank_id, valve_type):
        try:
            close_cmd = {
                "tank_id": tank_id,
                "valve_type": valve_type,
                "action": "close",
                "duration_ms": 0,
                "amount_ml": 0,
                "timestamp": datetime.utcnow().isoformat(),
                "safety_close": True
            }
            topic = f"{self.control_topic}/{tank_id}/{valve_type}"
            self.mqtt_client.publish(topic, json.dumps(close_cmd))
            logger.warning(f"Sent safety CLOSE command for {tank_id} {valve_type}")
        except Exception as e:
            logger.error(f"Failed to send close command: {e}")
    
    def issue_command(self, tank_id, calculation_result):
        commands = []
        
        try:
            if not self._check_rate_limit(tank_id):
                logger.warning(f"Command rejected for {tank_id}: rate limited")
                return commands
            
            valid, water_ml, nutrient_ml = self._validate_calculation_result(calculation_result)
            if not valid:
                logger.error(f"Invalid calculation result for {tank_id}")
                return commands
            
            water_duration_ms = self.calculate_open_duration_ms(
                water_ml, self.WATER_FLOW_RATE_ML_PER_MS, self.MAX_WATER_DURATION_MS
            )
            nutrient_duration_ms = self.calculate_open_duration_ms(
                nutrient_ml, self.NUTRIENT_FLOW_RATE_ML_PER_MS, self.MAX_NUTRIENT_DURATION_MS
            )
            
            if water_duration_ms == 0 and nutrient_duration_ms == 0:
                return commands
            
            if water_duration_ms > 0:
                water_cmd = {
                    "tank_id": tank_id,
                    "valve_type": "water",
                    "action": "open",
                    "duration_ms": water_duration_ms,
                    "amount_ml": water_ml,
                    "timestamp": datetime.utcnow().isoformat(),
                    "auto_close": True
                }
                commands.append(water_cmd)
                self._send_command(water_cmd)
                self._record_control(tank_id, "water", water_duration_ms, water_ml, nutrient_ml)
                self._valve_state[f"{tank_id}_water"] = {
                    "open": True,
                    "duration": water_duration_ms,
                    "start_time": datetime.utcnow()
                }
            
            if nutrient_duration_ms > 0:
                nutrient_cmd = {
                    "tank_id": tank_id,
                    "valve_type": "nutrient",
                    "action": "open",
                    "duration_ms": nutrient_duration_ms,
                    "amount_ml": nutrient_ml,
                    "timestamp": datetime.utcnow().isoformat(),
                    "auto_close": True
                }
                commands.append(nutrient_cmd)
                self._send_command(nutrient_cmd)
                if water_duration_ms <= 0:
                    self._record_control(tank_id, "nutrient", nutrient_duration_ms, water_ml, nutrient_ml)
                self._valve_state[f"{tank_id}_nutrient"] = {
                    "open": True,
                    "duration": nutrient_duration_ms,
                    "start_time": datetime.utcnow()
                }
            
            print(f"Issued commands for {tank_id}: water={water_duration_ms}ms, nutrient={nutrient_duration_ms}ms")
            
        except Exception as e:
            logger.error(f"Critical error issuing command for {tank_id}: {e}", exc_info=True)
            self._emergency_close(tank_id)
            commands = []
        
        return commands
    
    def _emergency_close(self, tank_id):
        logger.critical(f"EMERGENCY CLOSE triggered for {tank_id}")
        self._send_close_command(tank_id, "water")
        self._send_close_command(tank_id, "nutrient")
    
    def check_valve_timeouts(self):
        now = datetime.utcnow()
        for valve_key, state in list(self._valve_state.items()):
            if state["open"]:
                elapsed = (now - state["start_time"]).total_seconds() * 1000
                if elapsed > state["duration"] + 1000:
                    tank_id, valve_type = valve_key.rsplit("_", 1)
                    logger.warning(f"Valve timeout detected: {valve_key}")
                    self._send_close_command(tank_id, valve_type)
                    state["open"] = False
    
    def _send_command(self, command):
        try:
            topic = f"{self.control_topic}/{command['tank_id']}/{command['valve_type']}"
            payload = json.dumps(command)
            self.mqtt_client.publish(topic, payload)
        except Exception as e:
            logger.error(f"Failed to send command: {e}")
    
    def _record_control(self, tank_id, valve_type, duration_ms, water_ml, nutrient_ml):
        try:
            db: Session = SessionLocal()
            control = ValveControl(
                tank_id=tank_id,
                valve_type=valve_type,
                open_duration_ms=duration_ms,
                water_amount_ml=float(water_ml) if water_ml else 0,
                nutrient_amount_ml=float(nutrient_ml) if nutrient_ml else 0,
                executed=True
            )
            db.add(control)
            db.commit()
            db.close()
        except Exception as e:
            logger.error(f"Error recording control: {e}")
    
    def simulate_valve_operation(self, tank_id, valve_type, duration_ms):
        print(f"Simulating {valve_type} valve for {tank_id}: open for {duration_ms}ms")
        time.sleep(min(duration_ms / 1000, self.MAX_WATER_DURATION_MS / 1000 + 1))
        print(f"Valve {valve_type} for {tank_id} closed")
