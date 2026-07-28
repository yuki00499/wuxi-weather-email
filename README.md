# weather-email

一个用 Python + Flask 编写的天气邮件日报工具。定时从 Open-Meteo 获取指定城市的天气数据，生成中文 HTML 天气日报，通过 SMTP 发送。提供 Web UI 管理多任务，支持天气预览和极端天气预警。

## 功能特性

- **Web UI 仪表盘**：天气预览面板（多城市标签切换、AQI 色块、可折叠区域）、任务管理、发送记录
- **多任务系统**：每个任务独立配置城市、SMTP、收件人和发送时间
- **天气预览**：主页实时显示当前天气、逐时预报、多日预报，支持多城市一键切换
- **定时发送**：每天按设定时间自动发送天气日报
- **手动触发**：任务列表中可随时手动发送
- **极端天气预警**：接入和风天气 API，定时检测官方预警并自动发送通知邮件
- **丰富内容**：当前天气、体感温度、AQI 空气质量、湿度、风向风速、能见度、紫外线、日出日落
- **邮件内嵌图表**：逐时/多日气温趋势折线图（matplotlib 生成）
- **数据来源**：Open-Meteo（Geocoding + Forecast + Air Quality），无需 API Key
- **密码加密**：SMTP 密码和 API Key 使用 Fernet 加密存储，由 SECRET_KEY 派生
- **发送日志**：自动记录发送状态（成功/预警/失败），保留最近 200 条
- **SQLite 持久化**：Docker volume 保存数据，重建容器不丢失配置

## 技术栈

- Python 3.11
- Flask
- APScheduler
- SQLite
- requests / cryptography / matplotlib
- Docker / Docker Compose

## 快速开始

### 1. 克隆项目

```bash
git clone https://github.com/yuki00499/weather-email.git
cd weather-email
```

### 2. 设置环境变量

`SECRET_KEY` 用于密码加密，**必须设置**：

```bash
# 生成随机 SECRET_KEY
python -c "import secrets; print(secrets.token_hex(32))"
```

将生成的密钥填入 `docker-compose.yml` 中的 `SECRET_KEY` 环境变量。

### 3. 启动服务

```bash
docker compose up -d --build
```

默认映射端口 `8081:5000`，访问：

```text
http://localhost:8081
```

### 4. 创建天气邮件任务

进入 Web UI 后点击「新建任务」，填写：

- 任务名称和城市（支持中文名、英文名，坐标如 `30.07,118.57`）
- SMTP 服务器和端口
- SMTP 用户名、密码或授权码
- 发件人和收件人
- 每日发送时间

保存后，启用的任务会按设定时间自动发送。

## QQ 邮箱 SMTP 示例

| 配置项 | 示例 |
| --- | --- |
| SMTP 服务器 | `smtp.qq.com` |
| SMTP 端口 | `465` |
| 加密方式 | `SSL` |
| SMTP 用户名 | `your_email@qq.com` |
| SMTP 密码 | QQ 邮箱 SMTP 授权码 |
| 发件人地址 | `your_email@qq.com` |

## 极端天气预警（可选）

如需启用极端天气预警，需配置和风天气 API：

1. 访问 [和风天气控制台](https://console.qweather.com/) 注册并获取 API Host 和 API Key
2. 在任务编辑页的「极端天气预警」区域填入 API Host、API Key
3. 勾选「启用极端天气预警」，设置检测间隔（默认 30 分钟）

启用后，系统会定时检测所在城市的官方预警（台风、暴雨、高温等），发现预警自动发送通知邮件。

## 环境变量

| 变量 | 说明 | 必须 |
| --- | --- | --- |
| `SECRET_KEY` | 密码加密密钥，丢失会导致已存密码无法解密 | 是 |
| `LOG_FORMAT` | 日志格式，设为 `json` 切换为 JSON 结构化日志 | 否 |

## 数据持久化

Docker Compose 使用 volume 保存数据：

```yaml
volumes:
  - weather-email-data:/app/data
```

SQLite 数据库位于 `/app/data/weather-email.db`，重建容器不会丢失任务配置。

## 常用命令

```bash
# 构建并启动
docker compose up -d --build

# 查看运行状态
docker compose ps

# 查看日志
docker compose logs -f

# 停止服务
docker compose down

# 停止并删除持久化数据
docker compose down -v
```

## 项目结构

```text
.
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── README.md
├── run.py                        # 开发启动脚本
├── tests/                        # pytest 单元测试
├── app/
│   ├── main.py                   # Flask 路由 + APScheduler 定时任务
│   ├── models.py                 # SQLite CRUD + 密码加密 + 发送日志
│   ├── weather.py                # Open-Meteo 天气/空气质量 + 和风天气预警
│   ├── email_service.py          # HTML 邮件模板 + SMTP 发送 + 预警邮件
│   ├── chart.py                  # matplotlib 气温趋势折线图
│   ├── crypto.py                 # Fernet 密码加密/解密
│   ├── logging_config.py         # 结构化日志支持
│   ├── templates/                # Web UI 模板
│   │   ├── base.html
│   │   ├── index.html            # 仪表盘（天气预览 + 任务列表 + 发送记录）
│   │   ├── config.html           # 任务编辑页
│   │   └── _weather_preview.html # 天气预览面板局部
│   └── static/
│       └── style.css
├── send-weather-email.py         # 旧版独立脚本（已废弃）
└── trigger.py                    # 旧版手动触发脚本（已废弃）
```

## 数据来源

天气数据来自 [Open-Meteo](https://open-meteo.com/)：

- **Geocoding API**：城市名解析为坐标，支持中文/英文及小地点
- **Forecast API**：最多 16 天预报
- **Air Quality API**：欧洲 AQI 指数

极端天气预警来自 [和风天气](https://www.qweather.com/) 官方预警接口。

## 注意事项

- 容器时区为 `Asia/Hong_Kong`，发送时间按此时区计算
- SMTP 授权码和 API Key 会加密存储，切勿将明文密钥提交到 Git
- 首次启动时如无任务，会自动从旧版 `.env` 环境变量迁移配置
- Open-Meteo 非商业用途免费额度 10,000 次/天
- 和风天气免费订阅每日 1,000 次调用，检测间隔建议 ≥30 分钟
