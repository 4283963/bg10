import paho.mqtt.client as mqtt
import json
import time
import random
from datetime import datetime

class SensorSimulator:
    def __init__(self):
        self.broker = "localhost"
        self.port = 1883
        self.client = mqtt.Client("sensor_simulator")
        
        self.tanks = [
            {"id": "tank_001", "stage": "seedling", "base_ec": 1.2},
            {"id": "tank_002", "stage": "vegetative", "base_ec": 1.8},
            {"id": "tank_003", "stage": "flowering", "base_ec": 2.2},
            {"id": "tank_004", "stage": "fruiting", "base_ec": 2.5}
        ]
        
        self.current_ec = {}
        self.current_level = {}
        
        for tank in self.tanks:
            self.current_ec[tank["id"]] = tank["base_ec"]
            self.current_level[tank["id"]] = 75.0

    def on_connect(self, client, userdata, flags, rc):
        print(f"Simulator connected with code {rc}")
        client.subscribe("hydroponics/control/#")
    
    def on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode())
            tank_id = payload["tank_id"]
            valve_type = payload["valve_type"]
            duration_ms = payload["duration_ms"]
            amount_ml = payload["amount_ml"]
            
            print(f"[CONTROL] {tank_id} - {valve_type} valve open for {duration_ms}ms ({amount_ml:.1f}ml)")
            
            if valve_type == "water":
                level_increase = (amount_ml / 10000) * 100
                self.current_level[tank_id] = min(100, self.current_level[tank_id] + level_increase)
                
                if tank_id in self.current_ec:
                    current_volume = (self.current_level[tank_id] / 100) * 10000
                    current_nutrient = self.current_ec[tank_id] * (current_volume - amount_ml)
                    self.current_ec[tank_id] = current_nutrient / current_volume
            
            elif valve_type == "nutrient":
                if tank_id in self.current_ec:
                    current_volume = (self.current_level[tank_id] / 100) * 10000
                    nutrient_added = amount_ml * 10
                    current_nutrient = self.current_ec[tank_id] * current_volume
                    self.current_ec[tank_id] = (current_nutrient + nutrient_added) / current_volume
            
        except Exception as e:
            print(f"Error processing control message: {e}")

    def simulate_sensor_drift(self):
        for tank in self.tanks:
            tank_id = tank["id"]
            
            self.current_level[tank_id] -= random.uniform(0.2, 0.8)
            self.current_level[tank_id] = max(30, self.current_level[tank_id])
            
            ec_noise = random.uniform(-0.05, 0.05)
            self.current_ec[tank_id] += ec_noise
            self.current_ec[tank_id] = max(0.5, min(3.5, self.current_ec[tank_id]))

    def publish_sensor_data(self):
        for tank in self.tanks:
            tank_id = tank["id"]
            
            payload = {
                "ec": round(self.current_ec[tank_id], 2),
                "level": round(self.current_level[tank_id], 1),
                "temp": round(random.uniform(22, 28), 1),
                "timestamp": datetime.utcnow().isoformat()
            }
            
            topic = f"hydroponics/sensors/{tank_id}"
            self.client.publish(topic, json.dumps(payload))
            print(f"[SENSOR] {tank_id}: EC={payload['ec']}, Level={payload['level']}%, Temp={payload['temp']}°C")

    def run(self, interval=60):
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message
        self.client.connect(self.broker, self.port, 60)
        self.client.loop_start()
        
        print("Sensor simulator started")
        print(f"Publishing data every {interval} seconds")
        print("Tanks:", [t["id"] for t in self.tanks])
        print("-" * 60)
        
        try:
            while True:
                self.simulate_sensor_drift()
                self.publish_sensor_data()
                time.sleep(interval)
        except KeyboardInterrupt:
            print("\nStopping simulator...")
            self.client.loop_stop()
            self.client.disconnect()

if __name__ == "__main__":
    import sys
    interval = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    simulator = SensorSimulator()
    simulator.run(interval)
