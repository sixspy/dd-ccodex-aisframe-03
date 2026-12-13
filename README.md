# AIS 帧岸台实验室（52-aisframe）

所属领域：**系统与存储** · 子方向：畸形字节流对抗编解码。  
行业场景：海事 **AIS VDM** 岸台 — 六比特装甲、比特场抽取、VDM 分片拼装。

## 功能概览

- **armoring**：NMEA 校验 + six-bit 装甲还原  
- **vdm**：多片 AIVDM 分片拼装草稿  
- **fields**：比特场读取与常见消息类型解码  
- **timeline**：UTC 时隙册与航迹草稿/正式分层  
- **bitregistry**：**比特场登记表**驱动的十五个畸形切口空桩  

## 技术栈

- 后端：Python FastAPI + SQLite（`AISFRAME_DB`，默认 `data/aisframe.sqlite`）  
- 前端：Vue 3 静态页（`static/`）  
- 交付：`Dockerfile` + `docker-compose.yml`，服务端口 **15441**  

## 一键起栈（Docker）

```bash
docker compose up -d --build
```

浏览器访问：`http://localhost:15441/`  
默认账号：**ais01** / **ais01**

## 本地开发

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
set AISFRAME_DB=data/aisframe.sqlite
set AISFRAME_FIXTURES=fixtures
set PYTHONPATH=backend
.venv\Scripts\uvicorn aisframe.app:app --reload --port 15441
```

## 测试与行数

```bash
set PYTHONPATH=backend
pytest -q
python scripts/count_loc.py
```

夹具：`fixtures/vdm_samples.txt`（样例 VDM 行）、`fixtures/seed.json`（冷启动时隙与航迹）、
`fixtures/ais_mms_03.txt`（切口 03 船舶 MMSI 比特截断样本 AIS-MMS-03）。

## 切口 03 · 船舶 MMSI 比特截断口径

选定 **甲路径 · 无状态硬拒**：MMSI 三十比特场不足的电文当场拒纳 ——
不落解码册、不占时隙、不进航迹草稿层与正式航迹册，草稿廊不存坏电文载荷，
仅累计截断拒译数待岸台重收合规帧。乙路径（截断字节留证草稿廊并派生修订帧）
不启用，两路口径不得混用。验证：`tests/test_mmsi_trunc.py`。

## 与姊妹母仓差异

| 仓 | 登记机制 | 场景 |
| --- | --- | --- |
| 50-walseg | 页型表 | WAL 段文件 |
| 51-mllpbench | 段型目录 | HL7 MLLP |
| **52-aisframe** | **比特场登记表** | AIS VDM |