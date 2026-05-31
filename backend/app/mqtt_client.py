import paho.mqtt.client as mqtt
import json
import os
import logging
import threading
import time
from dotenv import load_dotenv
from datetime import datetime
from sqlalchemy.orm import Session
from .database import SessionLocal
from .models import SensorData
from .calculation_engine import CalculationEngine
from .valve_controller import ValveController

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class MQTTClient:
    def __init__(self):
        self.broker = os.getenv("MQTT_BROKER", "localhost")
        self.port = int(os.getenv("MQTT_PORT", 1883))
        self.topic_sensor = os.getenv("MQTT_TOPIC_SENSOR", "hydroponics/sensors/+")
        self.topic_control = os.getenv("MQTT_TOPIC_CONTROL", "hydroponics/control")
        
        self.client = mqtt.Client("hydroponics_controller")
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message
        self.client.on_disconnect = self.on_disconnect
        
        self.calc_engine = CalculationEngine()
        self.valve_controller = ValveController(self.client, self.topic_control)
        
        self.watchdog_interval = 2
        self.watchdog_thread = None
        self.running = False
        
        self.MIN_EC = 0.3
        self.MAX_EC = 5.0
        self.MIN_LEVEL = 5.0
        self.MAX_LEVEL = 100.0
        self.MIN_TEMP = 5.0
        self.MAX_TEMP = 50.0
    
    def _prevalidate_sensor_data(self, payload):
        errors = []
        
        ec = payload.get("ec")
        if ec is None:
            errors.append("EC value missing")
        elif not isinstance(ec, (int, float)):
            errors.append(f"Invalid EC type: {type(ec)}")
        elif ec < self.MIN_EC or ec > self.MAX_EC:
            errors.append(f"EC out of bounds: {ec}")
        
        level = payload.get("level")
        if level is None:
            errors.append("Level value missing")
        elif not isinstance(level, (int, float)):
            errors.append(f"Invalid Level type: {type(level)}")
        elif level < self.MIN_LEVEL or level > self.MAX_LEVEL:
            errors.append(f"Level out of bounds: {level}")
        
        temp = payload.get("temp")
        if temp is None:
            pass
        elif not isinstance(temp, (int, float)):
            errors.append(f"Invalid Temp type: {type(temp)}")
        elif temp < self.MIN_TEMP or temp > self.MAX_TEMP:
            errors.append(f"Temp out of bounds: {temp}")
        
        return len(errors) == 0, errors
    
    def on_connect(self, client, userdata, flags, rc):
        print(f"Connected to MQTT broker with code {rc}")
        if rc == 0:
            client.subscribe(self.topic_sensor)
            print(f"Subscribed to topic: {self.topic_sensor}")
        else:
            logger.error(f"Failed to connect, return code {rc}")
    
    def on_disconnect(self, client, userdata, rc):
        logger.warning(f"Disconnected from MQTT broker with code {rc}")
        if rc != 0:
            logger.warning("Unexpected disconnection. Attempting to reconnect...")
    
    def on_message(self, client, userdata, msg):
        try:
            topic_parts = msg.topic.split("/")
            if len(topic_parts) < 3:
                logger.warning(f"Invalid topic format: {msg.topic}")
                return
            
            tank_id = topic_parts[-1]
            
            try:
                payload = json.loads(msg.payload.decode())
            except json.JSONDecodeError as e:
                logger.error(f"Failed to parse JSON from {tank_id}: {e}")
                return
            
            valid, validation_errors = self._prevalidate_sensor_data(payload)
            
            if not valid:
                logger.warning(f"[{tank_id}] Pre-validation failed: {validation_errors}")
            
            print(f"Received sensor data from {tank_id}: {payload}")
            
            self._store_sensor_data(tank_id, payload)
            
            try:
                result = self.calc_engine.calculate_dosage(
                    tank_id=tank_id,
                    ec_value=payload.get("ec"),
                    water_level=payload.get("level"),
                    temperature=payload.get("temp", 25)
                )
                
                if result.get("fallback_used"):
                    source = result.get("fallback_source", "unknown")
                    logger.info(f"[{tank_id}] Fallback used: {source}")
                
                if result["needs_adjustment"]:
                    self.valve_controller.issue_command(tank_id, result)
                
            except Exception as e:
                logger.error(f"[{tank_id}] Calculation pipeline failed: {e}", exc_info=True)
            
        except Exception as e:
            logger.error(f"Critical error processing message: {e}", exc_info=True)
    
    def _store_sensor_data(self, tank_id, payload):
        try:
            db: Session = SessionLocal()
            
            ec_value = payload.get("ec")
            water_level = payload.get("level")
            temperature = payload.get("temp")
            
            if ec_value is not None:
                try:
                    ec_value = float(ec_value)
                except (TypeError, ValueError):
                    ec_value = None
            
            if water_level is not None:
                try:
                    water_level = float(water_level)
                except (TypeError, ValueError):
                    water_level = None
            
            if temperature is not None:
                try:
                    temperature = float(temperature)
                except (TypeError, ValueError):
                    temperature = None
            
            sensor_data = SensorData(
                tank_id=tank_id,
                ec_value=ec_value if ec_value is not None else 0,
                water_level=water_level if water_level is not None else 0,
                temperature=temperature if temperature is not None else 25
            )
            db.add(sensor_data)
            db.commit()
            db.close()
        except Exception as e:
            logger.error(f"Error storing sensor data: {e}")
    
    def _watchdog_loop(self):
        while self.running:
            try:
                self.valve_controller.check_valve_timeouts()
            except Exception as e:
                logger.error(f"Watchdog error: {e}")
            time.sleep(self.watchdog_interval)
    
    def start(self):
        self.client.connect(self.broker, self.port, 60)
        self.client.loop_start()
        
        self.running = True
        self.watchdog_thread = threading.Thread(target=self._watchdog_loop, daemon=True)
        self.watchdog_thread.start()
        
        print("MQTT client started with watchdog")
    
    def stop(self):
        self.running = False
        if self.watchdog_thread:
            self.watchdog_thread.join(timeout=5)
        
        self.client.loop_stop()
        self.client.disconnect()
        print("MQTT client stopped")
