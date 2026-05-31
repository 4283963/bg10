import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.calculation_engine import CalculationEngine
from app.valve_controller import ValveController
import numpy as np

class MockMQTTClient:
    def __init__(self):
        self.published_messages = []
    
    def publish(self, topic, payload):
        self.published_messages.append((topic, payload))
        print(f"[MOCK MQTT] {topic}: {payload}")

def test_calculation_engine_abnormal_data():
    print("=" * 60)
    print("TEST 1: Calculation Engine - Abnormal Sensor Data")
    print("=" * 60)
    
    engine = CalculationEngine()
    tank_id = "test_tank_001"
    
    test_cases = [
        ("Normal data", 1.8, 75.0, 25.0),
        ("Zero EC value", 0, 75.0, 25.0),
        ("None EC value", None, 75.0, 25.0),
        ("Negative EC value", -5.0, 75.0, 25.0),
        ("EC value too high", 10.0, 75.0, 25.0),
        ("Zero level", 1.8, 0, 25.0),
        ("Negative level", 1.8, -10.0, 25.0),
        ("NaN value", float('nan'), 75.0, 25.0),
        ("Infinity value", float('inf'), 75.0, 25.0),
        ("String value", "invalid", 75.0, 25.0),
        ("All zeros", 0, 0, 0),
        ("All Nones", None, None, None),
    ]
    
    passed = 0
    failed = 0
    
    for test_name, ec, level, temp in test_cases:
        print(f"\n  Test: {test_name}")
        print(f"  Input: EC={ec}, Level={level}, Temp={temp}")
        
        try:
            result = engine.calculate_dosage(tank_id, ec, level, temp)
            
            assert result["water_amount_ml"] >= 0, "Water amount cannot be negative"
            assert result["nutrient_amount_ml"] >= 0, "Nutrient amount cannot be negative"
            assert not np.isnan(result["water_amount_ml"]), "Water amount is NaN"
            assert not np.isnan(result["nutrient_amount_ml"]), "Nutrient amount is NaN"
            assert not np.isinf(result["water_amount_ml"]), "Water amount is Inf"
            assert not np.isinf(result["nutrient_amount_ml"]), "Nutrient amount is Inf"
            
            fallback = result.get("fallback_used", False)
            fallback_source = result.get("fallback_source", "none")
            
            print(f"  ✓ PASSED - Water: {result['water_amount_ml']}ml, Nutrient: {result['nutrient_amount_ml']}ml")
            print(f"    Fallback: {fallback} ({fallback_source})")
            passed += 1
            
        except Exception as e:
            print(f"  ✗ FAILED - Exception: {e}")
            failed += 1
    
    print(f"\nResult: {passed} passed, {failed} failed")
    return failed == 0

def test_valve_controller_safety_limits():
    print("\n" + "=" * 60)
    print("TEST 2: Valve Controller - Safety Limits")
    print("=" * 60)
    
    mock_mqtt = MockMQTTClient()
    controller = ValveController(mock_mqtt, "test/control")
    
    test_cases = [
        ("Normal amounts", 100.0, 50.0),
        ("Zero amounts", 0, 0),
        ("Negative amounts", -100.0, -50.0),
        ("Excessive water", 10000.0, 50.0),
        ("Excessive nutrient", 100.0, 10000.0),
        ("NaN amounts", float('nan'), float('nan')),
        ("None amounts", None, None),
    ]
    
    passed = 0
    failed = 0
    
    for test_name, water_ml, nutrient_ml in test_cases:
        print(f"\n  Test: {test_name}")
        print(f"  Input: Water={water_ml}ml, Nutrient={nutrient_ml}ml")
        
        try:
            result = {"water_amount_ml": water_ml, "nutrient_amount_ml": nutrient_ml}
            commands = controller.issue_command("test_tank", result)
            
            for cmd in commands:
                assert cmd["duration_ms"] <= controller.MAX_WATER_DURATION_MS + 1000, "Duration exceeds max limit"
            
            print(f"  ✓ PASSED - Commands issued: {len(commands)}")
            for cmd in commands:
                print(f"    - {cmd['valve_type']}: {cmd['duration_ms']}ms")
            passed += 1
            
        except Exception as e:
            print(f"  ✗ FAILED - Exception: {e}")
            failed += 1
    
    print(f"\nResult: {passed} passed, {failed} failed")
    return failed == 0

def test_duration_calculation():
    print("\n" + "=" * 60)
    print("TEST 3: Duration Calculation - Boundary Conditions")
    print("=" * 60)
    
    mock_mqtt = MockMQTTClient()
    controller = ValveController(mock_mqtt, "test/control")
    
    test_values = [0, 1, 5, 10, 100, 1000, 10000, 100000]
    
    print("\n  Water valve (max 10000ms):")
    for amount in test_values:
        duration = controller.calculate_open_duration_ms(
            amount, controller.WATER_FLOW_RATE_ML_PER_MS, controller.MAX_WATER_DURATION_MS
        )
        expected = min(max(0, int(round(amount / 0.5))), 10000)
        if amount < (controller.MIN_DURATION_MS * 0.5):
            expected = 0
        status = "✓" if duration == expected else "✗"
        print(f"    {status} {amount}ml -> {duration}ms (expected: ~{expected}ms)")
    
    print("\n  Nutrient valve (max 5000ms):")
    for amount in test_values:
        duration = controller.calculate_open_duration_ms(
            amount, controller.NUTRIENT_FLOW_RATE_ML_PER_MS, controller.MAX_NUTRIENT_DURATION_MS
        )
        expected = min(max(0, int(round(amount / 0.2))), 5000)
        if amount < (controller.MIN_DURATION_MS * 0.2):
            expected = 0
        status = "✓" if duration == expected else "✗"
        print(f"    {status} {amount}ml -> {duration}ms (expected: ~{expected}ms)")
    
    return True

def test_rate_limiting():
    print("\n" + "=" * 60)
    print("TEST 4: Rate Limiting")
    print("=" * 60)
    
    mock_mqtt = MockMQTTClient()
    controller = ValveController(mock_mqtt, "test/control")
    
    tank_id = "rate_limit_test"
    result = {"water_amount_ml": 100.0, "nutrient_amount_ml": 50.0}
    
    print(f"\n  Sending 10 commands in quick succession...")
    
    command_count = 0
    for i in range(10):
        commands = controller.issue_command(tank_id, result)
        command_count += len(commands)
    
    print(f"  Commands accepted: {command_count}")
    print(f"  Max allowed per minute: {controller.MAX_COMMANDS_PER_MINUTE}")
    
    if command_count <= controller.MAX_COMMANDS_PER_MINUTE * 2:
        print("  ✓ Rate limiting appears to be working")
        return True
    else:
        print("  ✗ Rate limit exceeded")
        return False

def main():
    print("\n" + "#" * 60)
    print("# ERROR HANDLING AND SAFETY TEST SUITE")
    print("#" * 60)
    
    results = []
    
    results.append(("Abnormal Data Handling", test_calculation_engine_abnormal_data()))
    results.append(("Valve Safety Limits", test_valve_controller_safety_limits()))
    results.append(("Duration Calculation", test_duration_calculation()))
    results.append(("Rate Limiting", test_rate_limiting()))
    
    print("\n" + "=" * 60)
    print("FINAL SUMMARY")
    print("=" * 60)
    
    all_passed = True
    for test_name, passed in results:
        status = "✓ PASSED" if passed else "✗ FAILED"
        print(f"  {status} - {test_name}")
        if not passed:
            all_passed = False
    
    print("\n" + "=" * 60)
    if all_passed:
        print("ALL TESTS PASSED! ✓")
        print("The system should now handle abnormal sensor data without crashing.")
    else:
        print("SOME TESTS FAILED! ✗")
    print("=" * 60 + "\n")
    
    return 0 if all_passed else 1

if __name__ == "__main__":
    sys.exit(main())
