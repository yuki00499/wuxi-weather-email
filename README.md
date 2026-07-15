# weather-email

一个用 Python + Flask 编写的天气邮件日报工具。应用会定时从 Open-Meteo 获取指定城市的天气数据，生成中文 HTML 天气日报，并通过 SMTP 邮箱发送。项目内置 Web UI，可在浏览器中管理多个发送任务，也支持手动立即发送。

## 功能特性

- Web UI 管理天气邮件任务
- 支持多个任务，每个任务可独立配置城市、收件人、发件邮箱和发送时间
- 每天按设定时间自动发送天气日报
- 支持手动立即发送
- 天气内容包含当前天气、体感温度、湿度、风向风速、能见度、紫外线、日出日落
- 邮件内包含逐小时预报、未来 7 日预报和气温趋势折线图
- Open-Meteo 天气数据，WMO 码映射为中文天气描述
- 支持中文城市名和直接坐标输入（如 `30.07,118.57`），小地点也能精确查询
- SMTP 支持 SSL 和 STARTTLS，适配 QQ 邮箱等常见邮箱服务
- SQLite 持久化配置，Docker volume 保存数据

## 技术栈

- Python 3.11
- Flask
- APScheduler
- SQLite
- requests
- matplotlib
- Docker / Docker Compose

## 快速开始

### 1. 克隆项目

```bash
git clone https://github.com/yuki00499/weather-email.git
cd weather-email
```

### 2. 启动服务

```bash
docker compose up -d --build
```

当前 `docker-compose.yml` 默认映射端口为 `8081:5000`，启动后访问：

```text
http://localhost:8081
```

如果部署在服务器上，请访问：

```text
http://服务器IP:8081
```

### 3. 创建天气邮件任务

进入 Web UI 后点击「新建任务」，填写：

- 城市显示名称，例如 `无锡`
- 城市代码，例如 `Wuxi`（支持中文名、英文名，小地点可直接用坐标如 `30.07,118.57`）
- SMTP 服务器和端口
- SMTP 用户名、密码或授权码
- 发件人和收件人
- 每日发送时间

保存后，启用的任务会按设定时间自动发送。也可以在任务列表中点击「发送」立即测试。

## QQ 邮箱 SMTP 示例

QQ 邮箱通常使用授权码，而不是登录密码。

| 配置项 | 示例 |
| --- | --- |
| SMTP 服务器 | `smtp.qq.com` |
| SMTP 端口 | `465` |
| 加密方式 | `SSL` |
| SMTP 用户名 | `your_email@qq.com` |
| SMTP 密码 | QQ 邮箱 SMTP 授权码 |
| 发件人地址 | `your_email@qq.com` |

## 环境变量迁移

项目保留了旧版 `.env` 配置的迁移逻辑。首次启动时，如果 SQLite 中还没有任务，应用会读取环境变量并创建一个默认任务。

可参考 `.env.example`：

```env
SMTP_SERVER=smtp.qq.com
SMTP_PORT=465
SMTP_USE_SSL=true
SMTP_USERNAME=your_email@qq.com
SMTP_PASSWORD=your_smtp_authorization_code
SMTP_FROM=your_email@qq.com
SMTP_FROM_NAME=天气助手
EMAIL_TO=your_email@qq.com
SUBJECT_PREFIX=[天气日报]
SEND_HOUR=8
SEND_MINUTE=0
```

现在推荐直接通过 Web UI 配置任务。

## 数据持久化

Docker Compose 使用 volume 保存应用数据：

```yaml
volumes:
  - weather-email-data:/app/data
```

SQLite 数据库位于容器内：

```text
/app/data/weather-email.db
```

因此重建容器不会丢失 Web UI 中配置的任务。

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
```

如需同时删除持久化数据：

```bash
docker compose down -v
```

## 项目结构

```text
.
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── README.md
├── run.py                    # 开发启动脚本
├── app/
│   ├── main.py              # Flask 路由和 APScheduler 定时任务
│   ├── models.py            # SQLite 配置和任务存储
│   ├── weather.py           # Open-Meteo 天气获取、地理编码、中文映射、生活建议
│   ├── email_service.py     # HTML 邮件模板和 SMTP 发送
│   ├── chart.py             # 逐时/多日气温趋势折线图
│   ├── templates/           # Web UI 模板
│   └── static/              # Web UI 样式
├── send-weather-email.py    # 旧版独立脚本（未使用）
└── trigger.py               # 旧版手动触发脚本（未使用）
```

## 数据来源说明

天气数据来自 [Open-Meteo](https://open-meteo.com/)：

- **Geocoding API**: 城市名解析为坐标，支持中文/英文及小地点
- **Forecast API**: 最多 16 天预报，支持 CMA 中国气象局模型
- **免费使用**: 无需 API Key，非商业用途 10,000 次/天

数据通过 WMO 天气代码映射为中文描述，详见 `app/weather.py`。

## 注意事项

- 容器默认时区为 `Asia/Hong_Kong`
- 发送时间按 `Asia/Hong_Kong` 时区计算
- SMTP 授权码请妥善保存，不要提交真实密码到 Git 仓库
- Open-Meteo 非商业用途免费额度为 10,000 次/天，个人使用绰绰有余
- 无法通过城市名查询的小地点，可在城市代码处直接填入坐标（如 `30.07,118.57`）
- 如果 GitHub 页面没有显示详细说明，请确认根目录存在 `README.md`，并且修改后已经提交并推送到 GitHub

