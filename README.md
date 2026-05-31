# 室内植物工厂 - 自动化水培控制系统

基于MQTT和NumPy矩阵计算的智能水培控制系统，实现实时EC/液位监测、生长期驱动的水肥计算和电动水阀精确控制。

## 系统架构

```
┌─────────────────┐     MQTT      ┌─────────────────┐     HTTP      ┌─────────────────┐
│  传感器节点      │──────────────▶│  后端服务       │──────────────▶│   前端监控面板   │
│  (EC/液位/温度)  │   发布数据     │  (FastAPI)      │    REST API   │   (Chart.js)    │
└─────────────────┘               └─────────────────┘               └─────────────────┘
                                          │
                                          │ MQTT
                                          ▼
                                 ┌─────────────────┐
                                 │   电动水阀       │
                                 │  (毫秒级控制)    │
                                 └─────────────────┘
```

## 功能特性

### 1. 数据采集 (MQTT)
- 每分钟采集所有种植槽的EC值（营养液浓度）
- 实时液位监测
- 环境温度采集
- MQTT协议通信

### 2. 智能计算 (NumPy)
- 基于生长期的需求矩阵计算
- 温度修正系数应用
- 营养液浓度动态调整
- 液位补水量精确计算

**需求矩阵 (WATER_DEMAND_MATRIX):**
```
           18°C   25°C   32°C
幼苗期     0.8    1.0    1.2
生长期     1.2    1.5    1.8
开花期     1.5    2.0    2.5
结果期     2.0    2.8    3.5
```

### 3. 精准控制
- 毫秒级电动水阀开启时间计算
- 水阀流量系数校准
- 独立控制清水阀和营养液阀
- 控制指令MQTT下发

### 4. 数据可视化
- 实时种植槽状态监控
- 每日营养液消耗趋势图
- EC值历史变化曲线
- 水阀控制日志

## 快速开始

### 环境要求

- Python 3.8+
- MQTT Broker (推荐 Eclipse Mosquitto)

### 安装依赖

```bash
cd backend
pip install -r requirements.txt
```

### 启动 MQTT Broker

```bash
# macOS (使用 Homebrew)
brew install mosquitto
brew services start mosquitto

# 或直接运行
mosquitto
```

### 初始化数据

```bash
# 初始化生长阶段配置
python scripts/init_growth_stages.py

# 生成测试数据（可选，7天历史数据）
python scripts/generate_test_data.py 7
```

### 启动后端服务

```bash
cd backend
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

API文档: http://localhost:8000/docs

### 启动传感器模拟器（测试用）

```bash
# 新开终端，每60秒发送模拟数据
python backend/scripts/sensor_simulator.py 60
```

### 启动前端页面

直接在浏览器打开:
```
frontend/index.html
```

或使用本地HTTP服务:
```bash
cd frontend
python -m http.server 3000
# 访问 http://localhost:3000
```

## API 接口

### 传感器数据
- `GET /api/sensors/latest` - 获取最新传感器数据
- `GET /api/sensors/{tank_id}/history` - 获取历史数据

### 生长期管理
- `GET /api/growth-stages` - 获取所有种植槽生长期
- `PUT /api/growth-stages/{tank_id}` - 更新生长期

### 消耗统计
- `GET /api/consumption/daily` - 每日消耗统计

### 控制日志
- `GET /api/valve-controls` - 水阀控制记录

## MQTT 主题

### 传感器数据发布
```
hydroponics/sensors/{tank_id}
```
消息格式:
```json
{
  "ec": 1.85,
  "level": 72.5,
  "temp": 25.3,
  "timestamp": "2024-01-01T12:00:00"
}
```

### 控制指令发布
```
hydroponics/control/{tank_id}/{valve_type}
```
消息格式:
```json
{
  "tank_id": "tank_001",
  "valve_type": "water",
  "action": "open",
  "duration_ms": 2500,
  "amount_ml": 1250.0,
  "timestamp": "2024-01-01T12:00:00"
}
```

## 核心参数配置

编辑 `backend/.env`:

```env
MQTT_BROKER=localhost
MQTT_PORT=1883
MQTT_TOPIC_SENSOR=hydroponics/sensors/+
MQTT_TOPIC_CONTROL=hydroponics/control
DATABASE_URL=sqlite:///./hydroponics.db
SAMPLING_INTERVAL=60
```

## 生长期EC参考值

| 生长期 | 目标EC值 (mS/cm) |
|--------|------------------|
| 幼苗期 | 1.2              |
| 生长期 | 1.8              |
| 开花期 | 2.2              |
| 结果期 | 2.5              |

## 项目结构

```
bg10/
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py              # FastAPI 主入口
│   │   ├── api.py               # API 路由
│   │   ├── models.py            # 数据模型
│   │   ├── database.py          # 数据库配置
│   │   ├── mqtt_client.py       # MQTT 客户端
│   │   ├── calculation_engine.py # NumPy 计算引擎
│   │   └── valve_controller.py  # 水阀控制模块
│   ├── scripts/
│   │   ├── sensor_simulator.py  # 传感器模拟器
│   │   ├── init_growth_stages.py
│   │   └── generate_test_data.py
│   ├── requirements.txt
│   └── .env
├── frontend/
│   └── index.html               # 监控仪表盘
└── README.md
```

## 技术栈

**后端:**
- FastAPI - Web框架
- SQLAlchemy - ORM
- Paho-MQTT - MQTT客户端
- NumPy - 数值计算
- SQLite - 数据存储

**前端:**
- 原生HTML/JavaScript
- Chart.js - 数据可视化
