import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import engine
from app.models import (
    Base,
    SensorData, GrowthStage, ValveControl, NutrientConsumption,
    NutrientFormula, NutrientInventory, LowStockAlert, PurchaseOrder
)

def init_database():
    print("=" * 60)
    print("初始化数据库...")
    print("=" * 60)
    
    Base.metadata.create_all(bind=engine)
    
    print("\n已创建的表:")
    for table_name in Base.metadata.tables.keys():
        print(f"  ✓ {table_name}")
    
    print("\n" + "=" * 60)
    print("数据库初始化完成！")
    print("=" * 60)

if __name__ == "__main__":
    init_database()
