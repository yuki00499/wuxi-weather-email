# AGENTS.md — weather-email 项目指南

## 项目概述

自动获取天气数据并通过邮件发送天气日报的 Python 应用。
部署为 Docker 容器，提供 Web UI 配置页面，支持定时发送和手动触发。

## 技术栈

- **Python 3.11** + Flask (Web UI) + APScheduler (定时任务)
- **数据源**: Open-Meteo API（Geocoding + Forecast + Air Quality）
- **邮件**: SMTP (QQ邮箱等)，SSL/TLS
- **存储**: SQLite (data/weather-email.db)，支持多任务配置
- **密码加密**: cryptography (Fernet)，密钥由 SECRET_KEY 派生
- **图表**: matplotlib 内嵌折线图（今日逐时 + 多日趋势）
- **部署**: Docker + docker-compose，支持健康检查

## 目录结构

```
├── Dockerfile              # 构建镜像 + HEALTHCHECK
├── docker-compose.yml      # 端口8081:5000，volumes持久化 /app/data
├── requirements.txt        # requests, pytz, flask, apscheduler, cryptography, pytest
├── AGENTS.md               # 本文件
├── run.py                  # 统一入口（stdout encoding + main）
├── tests/                  # pytest 单元测试
│   ├── test_weather.py
│   ├── test_models.py
│   └── test_email_service.py
├── app/
│   ├── main.py             # 入口：Flask路由 + 定时任务调度 + 优雅关闭
│   ├── weather.py          # Open-Meteo API 调用 + WMO 天气码 + AQI + 生活建议
│   ├── email_service.py    # HTML邮件模板构建 + SMTP发送 + AQI/恶劣天气显示
│   ├── models.py           # SQLite CRUD + 密码加密存储 + 发送日志
│   ├── crypto.py           # Fernet 密码加密/解密
│   ├── logging_config.py   # 结构化 JSON 日志支持
│   ├── chart.py            # matplotlib 气温折线图
│   ├── templates/
│   │   ├── base.html, index.html, config.html
│   └── static/style.css
```

## 核心数据流

1. geocode_city(city) -> Open-Meteo Geocoding API -> (lat, lon)
2. fetch_weather(lat, lon) -> Open-Meteo Forecast API -> current + hourly + daily
3. fetch_air_quality(lat, lon) -> Open-Meteo Air Quality API -> AQI
4. build_html(data, config) -> 内嵌 CSS 的 HTML 邮件（含图表、AQI、恶劣天气警告）
5. send_email(config, html) -> SMTP 发送 + 记录发送日志

```
geocode_city() -> fetch_weather() + fetch_air_quality() -> build_html() -> send_email()
  (weather.py)       (weather.py)                            (email_service.py)
```

## 关键模块说明

### app/weather.py
- **数据源**: Open-Meteo（非 wttr.in），支持任意城市名或坐标
- **WMO 天气码映射**: WMO_CODES_CN（中文描述）、WMO_ICONS（emoji）
- **AQI**: fetch_air_quality() 获取欧洲 AQI 指数，映射为优/一般/中等/差/很差/极差
- **恶劣天气**: weather_code >= 95（雷暴/冰雹）自动标记
- **生活建议**: build_suggestion() 根据温度、天气码、UV 生成

### app/crypto.py
- Fernet 对称加密，密钥由 SECRET_KEY 经 PBKDF2 派生
- 加密值前缀 `enc:`，可检测是否已加密
- 解密失败时返回原值（SECRET_KEY 变更时降级处理）

### app/models.py
- 多任务支持，每个任务独立 SMTP 配置、城市、发送时间
- smtp_password 自动加密存储，读取时自动解密
- 发送日志表 send_logs，自动清理（保留最近 200 条）
- 首次启动自动从环境变量迁移配置

### app/email_service.py
- 内嵌 CSS 的响应式 HTML 邮件，兼容主流邮件客户端
- 包含：天气要点、AQI 显示、恶劣天气警告、逐时/逐日预报、图表、生活建议
- send_email() 支持 SSL 和 STARTTLS

### app/main.py
- Flask 路由: / (仪表盘 + 发送日志), /tasks/new (新建), /tasks/<id>/edit (编辑 + 测试发送), /health (健康检查)
- APScheduler 定时任务，支持多任务独立调度
- SIGNTERM/SIGINT 优雅关闭
- SECRET_KEY 从环境变量读取

### app/chart.py
- matplotlib 生成逐时气温折线图和多日趋势图
- 支持中文字体（Noto Sans CJK / WenQuanYi Micro Hei）

## 日志配置

- 默认文本格式: `2024-01-01 08:00:00 [INFO] message`
- 设置 `LOG_FORMAT=json` 切换为 JSON 结构日志

## Docker 部署

```bash
docker compose up -d --build    # 构建并启动
# 访问 http://<IP>:8081 配置SMTP后即可使用
```

- 端口映射: 8081:5000
- 数据持久化: volume weather-email-data -> /app/data
- 时区: Asia/Hong_Kong
- 健康检查: 每 30s 检测 /health 端点
- **必须设置 SECRET_KEY 环境变量**（安全+密码加密）

## 编码注意事项

- 所有 .py 文件头标注 # -*- coding: utf-8 -*-
- 中文字符串在字典和模板中直接使用
- Windows 终端输出中文需设置 sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
- SECRET_KEY 遗失会导致已加密的密码无法解密（降级为原值返回）
