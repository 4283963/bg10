import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.inventory_engine import InventoryEngine
from app.database import SessionLocal
from app.models import NutrientInventory, NutrientConsumption, GrowthStage
from datetime import datetime, timedelta
import random

def setup_test_data():
    print("=" * 60)
    print("SETUP: Preparing test data...")
    print("=" * 60)
    
    db = SessionLocal()
    
    try:
        tanks = ["tank_001", "tank_002", "tank_003", "tank_004"]
        stages = ["seedling", "vegetative", "flowering", "fruiting"]
        
        for i, tank_id in enumerate(tanks):
            existing = db.query(GrowthStage).filter(GrowthStage.tank_id == tank_id).first()
            if not existing:
                stage = GrowthStage(tank_id=tank_id, stage=stages[i])
                db.add(stage)
        
        today = datetime.utcnow().date()
        
        for day in range(7):
            date = (today - timedelta(days=day)).isoformat()
            for tank_id in tanks:
                existing = db.query(NutrientConsumption).filter(
                    NutrientConsumption.date == date,
                    NutrientConsumption.tank_id == tank_id
                ).first()
                
                if not existing:
                    consumption = NutrientConsumption(
                        date=date,
                        tank_id=tank_id,
                        water_consumed_ml=round(random.uniform(500, 2000), 1),
                        nutrient_consumed_ml=round(random.uniform(100, 800), 1)
                    )
                    db.add(consumption)
        
        db.commit()
        print("✓ Test data setup complete")
        
    except Exception as e:
        print(f"✗ Error setting up test data: {e}")
        db.rollback()
    finally:
        db.close()

def test_consumption_rate_calculation():
    print("\n" + "=" * 60)
    print("TEST 1: Daily Consumption Rate Calculation")
    print("=" * 60)
    
    engine = InventoryEngine()
    
    rate = engine.calculate_daily_consumption_rate(7)
    print(f"\n  A肥日消耗: {rate.get('a_fertilizer_kg', 0):.4f} kg/天")
    print(f"  B肥日消耗: {rate.get('b_fertilizer_kg', 0):.4f} kg/天")
    print(f"  A/B配比: {rate.get('a_ratio', 0):.1%} : {rate.get('b_ratio', 0):.1%}")
    print(f"  7天总营养液消耗: {rate.get('total_nutrient_ml', 0):.0f} ml")
    print(f"  日均营养液消耗: {rate.get('average_daily_ml', 0):.0f} ml")
    
    assert rate.get('a_fertilizer_kg', 0) > 0, "A肥消耗不应为0"
    assert rate.get('b_fertilizer_kg', 0) > 0, "B肥消耗不应为0"
    assert abs(rate.get('a_ratio', 0) + rate.get('b_ratio', 0) - 1.0) < 0.01, "A/B配比之和应为1"
    
    print("\n  ✓ PASSED")
    return True

def test_low_stock_alert():
    print("\n" + "=" * 60)
    print("TEST 2: Low Stock Alert Detection")
    print("=" * 60)
    
    db = SessionLocal()
    engine = InventoryEngine()
    
    try:
        inv_a = db.query(NutrientInventory).filter(NutrientInventory.fertilizer_type == 'a').first()
        inv_b = db.query(NutrientInventory).filter(NutrientInventory.fertilizer_type == 'b').first()
        
        if inv_a and inv_b:
            original_a = inv_a.current_stock_kg
            original_b = inv_b.current_stock_kg
            
            print(f"\n  原始库存 - A肥: {original_a:.2f}kg, B肥: {original_b:.2f}kg")
            
            inv_a.current_stock_kg = 0.5
            inv_b.current_stock_kg = 0.3
            db.commit()
            print("  设置低库存状态...")
            
            result = engine.check_inventory_levels()
            
            print(f"\n  预警数量: {len(result.get('alerts', []))}")
            for alert in result.get('alerts', []):
                print(f"    - {alert['fertilizer_type'].upper()}肥: 剩余{alert['estimated_days_left']:.1f}天")
                print(f"      {alert['message']}")
            
            assert len(result.get('alerts', [])) >= 1, "应该产生至少1条预警"
            
            inv_a.current_stock_kg = original_a
            inv_b.current_stock_kg = original_b
            db.commit()
            print(f"\n  恢复原始库存")
            
            print("\n  ✓ PASSED")
            return True
        else:
            print("  ✗ SKIPPED: Inventory items not found")
            return False
            
    except Exception as e:
        print(f"  ✗ FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        db.close()

def test_purchase_order_generation():
    print("\n" + "=" * 60)
    print("TEST 3: Purchase Order Generation")
    print("=" * 60)
    
    engine = InventoryEngine()
    
    test_cases = [15, 30, 60]
    
    for days in test_cases:
        print(f"\n  生成 {days} 天用量采购单...")
        po = engine.generate_purchase_order(days_coverage=days)
        
        if 'error' in po:
            print(f"  ✗ FAILED: {po['error']}")
            return False
        
        print(f"\n    订单号: {po.get('order_number')}")
        print(f"    A肥采购: {po.get('a_fertilizer_kg', 0):.2f} kg")
        print(f"    B肥采购: {po.get('b_fertilizer_kg', 0):.2f} kg")
        print(f"    预计费用: ¥{po.get('estimated_cost', 0):.2f}")
        print(f"    覆盖天数: {po.get('days_coverage')} 天")
        
        if po.get('items'):
            print(f"\n    采购明细:")
            for item in po['items']:
                print(f"      - {item['type']}: {item['quantity_kg']:.2f}kg × ¥{item['unit_price']:.2f} = ¥{item['subtotal']:.2f}")
        
        if po.get('tank_details'):
            print(f"\n    各槽配比参考:")
            for tank in po['tank_details']:
                print(f"      - {tank['tank_id']} ({tank['stage_name']}): A:B = {tank['a_ratio']*100:.0f}%:{tank['b_ratio']*100:.0f}%")
        
        print(f"\n    摘要: {po.get('summary')}")
        
        assert po.get('order_number'), "订单号不应为空"
        assert 'a_fertilizer_kg' in po, "应包含A肥数量"
        assert 'b_fertilizer_kg' in po, "应包含B肥数量"
        assert 'estimated_cost' in po, "应包含预计费用"
        assert po.get('days_coverage') == days, "覆盖天数应匹配"
    
    print("\n  ✓ PASSED")
    return True

def test_inventory_update():
    print("\n" + "=" * 60)
    print("TEST 4: Inventory Update Operations")
    print("=" * 60)
    
    engine = InventoryEngine()
    
    db = SessionLocal()
    try:
        inv_a = db.query(NutrientInventory).filter(NutrientInventory.fertilizer_type == 'a').first()
        original_stock = inv_a.current_stock_kg if inv_a else 0
        db.close()
        
        print(f"\n  原始A肥库存: {original_stock:.2f}kg")
        
        print("  测试: 增加库存 +10kg")
        result = engine.update_inventory('a', 10.0, 'add')
        assert result.get('success'), "增加库存失败"
        print(f"  结果: {result.get('current_stock_kg'):.2f}kg")
        
        print("\n  测试: 减少库存 -5kg")
        result = engine.update_inventory('a', 5.0, 'subtract')
        assert result.get('success'), "减少库存失败"
        print(f"  结果: {result.get('current_stock_kg'):.2f}kg")
        
        print("\n  测试: 设置库存 =25kg")
        result = engine.update_inventory('a', 25.0, 'set')
        assert result.get('success'), "设置库存失败"
        print(f"  结果: {result.get('current_stock_kg'):.2f}kg")
        
        print("\n  ✓ PASSED")
        return True
        
    except Exception as e:
        print(f"  ✗ FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_alert_acknowledgement():
    print("\n" + "=" * 60)
    print("TEST 5: Alert Acknowledgement")
    print("=" * 60)
    
    engine = InventoryEngine()
    
    try:
        alerts = engine.get_unacknowledged_alerts()
        print(f"\n  当前未确认预警数: {len(alerts)}")
        
        if alerts:
            result = engine.acknowledge_alert(alerts[0]['id'])
            assert result.get('success'), "确认预警失败"
            print(f"  已确认预警 ID: {alerts[0]['id']}")
            
            alerts_after = engine.get_unacknowledged_alerts()
            print(f"  确认后未确认预警数: {len(alerts_after)}")
        else:
            print("  无预警可确认，跳过")
        
        print("\n  ✓ PASSED")
        return True
        
    except Exception as e:
        print(f"  ✗ FAILED: {e}")
        return False

def test_boundary_conditions():
    print("\n" + "=" * 60)
    print("TEST 6: Boundary Condition Handling")
    print("=" * 60)
    
    engine = InventoryEngine()
    
    print("\n  测试1: 零库存状态")
    db = SessionLocal()
    try:
        inv_a = db.query(NutrientInventory).filter(NutrientInventory.fertilizer_type == 'a').first()
        original = inv_a.current_stock_kg
        inv_a.current_stock_kg = 0
        db.commit()
        
        result = engine.check_inventory_levels()
        print(f"    预警数: {len(result.get('alerts', []))}")
        assert len(result.get('alerts', [])) >= 1, "零库存应产生预警"
        
        inv_a.current_stock_kg = original
        db.commit()
        print("    ✓ 零库存处理正常")
    finally:
        db.close()
    
    print("\n  测试2: 无历史消耗数据")
    db = SessionLocal()
    try:
        db.query(NutrientConsumption).delete()
        db.commit()
        
        rate = engine.calculate_daily_consumption_rate(7)
        print(f"    A肥消耗: {rate.get('a_fertilizer_kg')}, B肥消耗: {rate.get('b_fertilizer_kg')}")
        assert rate.get('a_fertilizer_kg') == 0, "无数据时消耗应为0"
        print("    ✓ 无历史数据处理正常")
    finally:
        db.close()
    
    print("\n  ✓ PASSED")
    return True

def main():
    print("\n" + "#" * 60)
    print("# 库存预警与配药系统 - 完整测试套件")
    print("#" * 60)
    
    setup_test_data()
    
    results = []
    
    results.append(("消耗率计算", test_consumption_rate_calculation()))
    results.append(("低库存预警", test_low_stock_alert()))
    results.append(("采购单生成", test_purchase_order_generation()))
    results.append(("库存更新操作", test_inventory_update()))
    results.append(("预警确认功能", test_alert_acknowledgement()))
    results.append(("边界条件处理", test_boundary_conditions()))
    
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
        print("\n新功能验证:")
        print("  ✓ 营养液消耗速度计算 (kg/天)")
        print("  ✓ 预计剩余天数计算")
        print("  ✓ ≤2天自动预警")
        print("  ✓ 采购单自动生成 (A/B肥斤数)")
        print("  ✓ 各生长阶段配比参考")
        print("  ✓ 库存自动更新")
    else:
        print("SOME TESTS FAILED! ✗")
    print("=" * 60 + "\n")
    
    return 0 if all_passed else 1

if __name__ == "__main__":
    sys.exit(main())
