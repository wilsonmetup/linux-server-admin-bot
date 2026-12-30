# 🤖 Linux Server Admin Bot

<p align="left">
  <img src="https://github.com/ArtCC/linux-server-admin-bot/blob/main/assets/linux-server-admin-bot.png" alt="Linux Server Admin Bot" width="175"/>
</p>

[![Python Version](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
[![Docker](https://img.shields.io/badge/docker-ready-brightgreen.svg)](Dockerfile)

Telegram bot for monitoring Ubuntu servers. Monitor system resources and receive automated alerts - all from Telegram.

## ✨ Features

### 📊 System Monitoring
- **CPU**: Real-time usage, per-core breakdown, frequency, load average
- **Memory**: RAM and swap usage with detailed breakdown
- **Disk**: Root partition space usage

### 🐳 Docker (read only)
- Containers grouped by Compose project, 10 per page
- Container detail view with CPU, memory, network, disk, processes, IP, ports
- No actions: the bot cannot start, stop or restart anything
- Container status with health indicators
- Says when Docker does not answer, instead of showing an empty list

### 🔔 Automated Alerts
- Configurable thresholds for CPU, RAM, and disk
- One message when a problem starts and one when it ends, only if it lasts (`ALERT_CONFIRM_CHECKS`)
- CPU and memory of each container against its own limits (95% by default)
- Container out of memory: the cause, its state and the last log lines, with secrets hidden
- Processes killed by the kernel for lack of memory, at most one message per hour
- Messages are sent again when Telegram was unreachable
- `/silenzia 60` holds the alerts, for example during a deploy; it only affects the bot's own messages

### 📱 Mini App (optional)
- A read-only page inside Telegram: problems first, containers, system, alerts, charts up to 30 days ([details](#-mini-app))

The bot writes in Italian; its texts are in `bot/texts.py`, those of the Mini App in `frontend/src`.

### 🔒 Security
- Only the listed users, only in private chats; everyone else gets no answer
- Rate limiting per user, buttons included
- Docker is reached through a socket proxy that allows six GET calls and nothing else (version, list, stats, logs, events, ping)
- `docker inspect` is not allowed, because it returns the environment variables of the containers
- No host network, no host PID namespace, read-only filesystem, no capabilities
- The bot token is masked in the logs

## 🚀 Quick Start

### Prerequisites
- Ubuntu server (18.04+)
- Docker and Docker Compose
- Telegram Bot Token ([create one](https://t.me/botfather))
- Your Telegram User ID ([get it](https://t.me/userinfobot))

### Installation

1. **Clone the repository**
```bash
git clone https://github.com/artcc/linux-server-admin-bot.git
cd linux-server-admin-bot
```

2. **Configure environment**
```bash
cp .env.example .env
nano .env
```

Edit `.env` with your values:
```env
TELEGRAM_BOT_TOKEN=your_bot_token_here
TELEGRAM_ALLOWED_USER_IDS=123456789,987654321

CPU_ALERT_THRESHOLD=80
MEMORY_ALERT_THRESHOLD=80
DISK_ALERT_THRESHOLD=90
```

3. **Build and run**
```bash
./setup.sh
```
`setup.sh` also writes `DOCKER_GID` (the group that owns the Docker socket) in `.env`. To do it by hand:
`stat -c %g /var/run/docker.sock` on Linux, `0` on macOS; then `docker compose up -d --build`.

4. **Check logs**
```bash
docker compose logs -f
```

5. **Start chatting with your bot on Telegram!**

## 📖 Usage

### 🎨 Interactive Menu

The bot features a **beautiful interactive menu** with inline keyboard buttons for easy navigation:

- **Main Menu**: Access all features with a single tap
- **System Monitoring**: CPU, Memory, Disk
- **Quick Navigation**: Back buttons and menu shortcuts

Just type `/start` to see the interactive menu!

### Available Commands

#### Basic
- `/start` - Welcome message with interactive menu
- `/help` - Show all available commands
- `/app` - Open the Mini App
- `/status` - Overall system status summary

#### System Monitoring
- `/cpu` - Detailed CPU information
- `/memory` - Memory usage
- `/disk` - Disk space usage
- `/temp` - System temperature sensors
- `/uptime` - System uptime

#### Docker
- `/docker` - Docker containers (read only)

#### Alerts
- `/alerts` - Thresholds and open alerts
- `/silenzia 60` or `/silenzia 2h` - Hold the alerts (max 24 hours); `/silenzia 0` turns them back on

From a deploy script, on the server:
```bash
docker exec linux-server-admin-bot python silenzia.py 30
```
At the end the bot tells which problems are still open. The silence survives a restart.

#### Info
- `/author` - Bot author information

## 📱 Mini App

A read-only web page inside Telegram: what needs attention first, then containers, system and alerts, with charts of
the last hour up to 30 days. Open it with `/app` or with the menu button of the chat. Without `WEBAPP_URL` it is off
and the bot works as before; the history is collected anyway.

```
Telegram ──https──> your proxy (TLS) ──webapp network──> bot :8080 ──> SQLite in the bot-data volume
                                                              └──> docker-proxy (read only) ──> Docker
```

The API runs in the process of the bot, so it uses the same readings, alerts and list of users. It serves the built
frontend too. It publishes no port: only a proxy that joins the `linux-server-admin-bot_webapp` network reaches it.

### Turn it on

1. Point a domain, or a subdomain, to the server.
2. Set `WEBAPP_URL=https://monitor.example.com` in `.env`, then run `./setup.sh` (builds image and frontend) or
   `docker compose up -d --build`.
3. Add [`deploy/Caddyfile.example`](deploy/Caddyfile.example) to your Caddy, with your domain. If ports 80 and 443
   already belong to the Caddy of another project, use that one: a second proxy could not take them.
4. Let that Caddy join the network, in **its** compose file, so it stays there when it is created again:
   ```yaml
   services:
     caddy:
       networks: [default, bot-webapp]
   networks:
     bot-webapp:
       external: true
       name: linux-server-admin-bot_webapp
   ```
   The bot must have started once before, because it creates the network.
5. Write `/app` to the bot. BotFather needs no setting for this button.

With another proxy: forward everything to `linux-server-admin-bot:8080`; `/api` and the pages are on the same address.

### Who can open it

- The page sends the data signed by Telegram (`initData`); the bot checks the signature with its token, refuses data
  older than 5 minutes and users that are not in `TELEGRAM_ALLOWED_USER_IDS`.
- Then it gives a session of 60 minutes, kept only in the memory of the page. After that, close and open the Mini App.
- Every answer except `/api/health` and the login needs the session and has a limit of calls per minute. None is cached.
- There are no actions on Docker, no Swagger page, and the errors do not tell internal details.

| Call | Answer |
|---|---|
| `GET /api/health` | The server is up, nothing else |
| `POST /api/session` | A session, in exchange for `initData` |
| `GET /api/overview`, `/api/system` | Server now, Docker counts, state of the history |
| `GET /api/containers`, `/api/containers/{id}` | Containers with CPU and memory against their limits |
| `GET /api/history?metric=&range=&container=` | `cpu`, `memory`, `swap`, `disk`, `container_cpu`, `container_memory` for `1h`, `6h`, `24h`, `7d`, `30d` |
| `GET /api/alerts` | Open alerts, ended ones since the bot started, thresholds |

### History

SQLite, in `/data/monitoring.sqlite3` inside the `bot-data` volume: it survives a new container. One sample per minute
with CPU, memory, swap, disk and Docker counts of the server, plus CPU and memory of each running container. Samples
older than `HISTORY_RETENTION_DAYS` are deleted every hour. With 25 containers and 30 days it takes 100-150 MB of disk.

Backup, also while the bot is running:
```bash
docker compose exec linux-server-admin-bot python -c "import sqlite3; sqlite3.connect('/data/monitoring.sqlite3').backup(sqlite3.connect('/data/backup.sqlite3'))"
docker compose cp linux-server-admin-bot:/data/backup.sqlite3 ./monitoring-backup.sqlite3
docker compose exec linux-server-admin-bot rm /data/backup.sqlite3
```

Restore:
```bash
docker compose stop linux-server-admin-bot
docker compose run --rm --no-deps -T linux-server-admin-bot sh -c 'rm -f /data/monitoring.sqlite3*; umask 077; cat > /data/monitoring.sqlite3' < monitoring-backup.sqlite3
docker compose up -d
```

### Frontend

React, TypeScript, Vite and Recharts, in `frontend/`. The image builds it; for the checks: `make frontend-check`.

### Troubleshooting

- **"Aprila da Telegram"**: the page was opened in a browser. Use `/app`.
- **"Sessione scaduta" as soon as it opens**: the clock of the server is wrong, check `timedatectl`.
- **"Accesso non consentito"**: the user is not in `TELEGRAM_ALLOWED_USER_IDS`.
- **502 from the proxy**: it is not in the `linux-server-admin-bot_webapp` network, or the bot is off.
- **`/app` says it is not configured**: `WEBAPP_URL` is empty or is not an https address; the log says which.
- **Empty charts**: the history starts with the first run of this version.
- **"Il bot non riesce a salvare lo storico"**: the log says why. If the file is damaged, stop the bot, restore a backup
  or delete `/data/monitoring.sqlite3*`, and start it again: a new history begins.

## 🏗️ Architecture

```
linux-server-admin-bot/
├── bot/
│   ├── texts.py              # Everything the bot writes
│   ├── screens.py            # What each command and button shows
│   ├── handlers/             # Commands and buttons
│   ├── services/             # System, Docker, alerts, outgoing messages
│   ├── monitors/             # Periodic checks
│   ├── webapp/               # API of the Mini App: login, answers, headers
│   ├── models/               # Data models
│   └── utils/                # Authorization, rate limiting, keyboards
├── config/                   # Configuration
│   ├── settings.py           # Pydantic settings
│   ├── constants.py          # Constants and enums
│   └── logger.py             # Logging setup
├── frontend/                 # Mini App (React)
├── deploy/                   # Example of the HTTPS proxy
├── tests/                    # Unit tests
├── docs/                     # Documentation
├── main.py                   # Application entry point
├── silenzia.py               # Silence, also from a deploy script
├── Dockerfile                # Multi-stage Docker build
├── docker-compose.yml        # Docker Compose config
└── requirements.txt          # Python dependencies
```

### Design Principles
- **Separation of Concerns**: Clear separation between handlers, services, and utilities
- **Type Safety**: Full type hints and Pydantic validation
- **Testability**: Dependency injection and comprehensive tests
- **Security**: Authorization, rate limiting, and audit logging
- **Observability**: Structured logging and error handling
- **Scalability**: Async/await patterns for concurrent operations

## 🔧 Configuration

### Environment Variables

| Variable | Description | Required | Default |
|----------|-------------|----------|---------|
| `TELEGRAM_BOT_TOKEN` | Telegram Bot API token | ✅ Yes | - |
| `TELEGRAM_ALLOWED_USER_IDS` | Comma-separated user IDs | ✅ Yes | - |
| `CPU_ALERT_THRESHOLD` | CPU usage alert threshold (%) | ❌ No | 80 |
| `MEMORY_ALERT_THRESHOLD` | Memory usage alert threshold (%) | ❌ No | 80 |
| `DISK_ALERT_THRESHOLD` | Disk usage alert threshold (%) | ❌ No | 90 |
| `CONTAINER_CPU_ALERT_THRESHOLD` | CPU given to a container, alert threshold (%) | ❌ No | 95 |
| `CONTAINER_MEMORY_ALERT_THRESHOLD` | Memory given to a container, file cache excluded, alert threshold (%) | ❌ No | 95 |
| `ALERT_CHECK_INTERVAL` | Alert check interval (seconds) | ❌ No | 300 |
| `ALERT_CONFIRM_CHECKS` | Checks in a row to start or end an alert | ❌ No | 2 |
| `RATE_LIMIT_CALLS` | Max calls per period, buttons included | ❌ No | 30 |
| `RATE_LIMIT_PERIOD` | Rate limit period (seconds) | ❌ No | 60 |
| `DOCKER_GID` | Group that owns the Docker socket (`setup.sh` writes it) | ✅ Yes | - |
| `TZ` | Time zone of dates | ❌ No | Europe/Rome |
| `LOG_LEVEL` | Logging level | ❌ No | INFO |
| `WEBAPP_URL` | Public https address of the Mini App; empty: off | ❌ No | - |
| `WEBAPP_PORT` | Port inside the container, never published | ❌ No | 8080 |
| `WEBAPP_AUTH_MAX_AGE_SECONDS` | Max age of the login data of Telegram (30-3600) | ❌ No | 300 |
| `WEBAPP_SESSION_MINUTES` | Length of a session of the Mini App (5-1440) | ❌ No | 60 |
| `WEBAPP_RATE_LIMIT` | Calls per minute of a user of the Mini App | ❌ No | 120 |
| `METRICS_INTERVAL_SECONDS` | Seconds between two samples of the history (10-3600) | ❌ No | 60 |
| `HISTORY_RETENTION_DAYS` | Days of history kept (1-365) | ❌ No | 30 |
| `HISTORY_MAX_POINTS` | Max points of a chart (50-2000) | ❌ No | 300 |
| `DATABASE_PATH` | File of the history | ❌ No | /data/monitoring.sqlite3 |

### Docker Access

The bot has one volume, `bot-data`, with the silence, the killed processes counter and the history of the metrics, and reads `/sys/fs/cgroup` of the host (read only) for the limits of the containers. Only `docker-proxy` mounts the Docker socket, on an internal network that nothing else uses.
CPU, memory and uptime are those of the host; on macOS, those of the Docker Desktop virtual machine.

## 🎨 Bot Avatar

You can use the official bot avatar for your own instance:

<p align="left">
  <img src="https://github.com/ArtCC/linux-server-admin-bot/blob/main/assets/linux-server-admin-bot.png" alt="Bot Avatar" width="200"/>
</p>

**Download**: [linux-server-admin-bot.png](https://github.com/ArtCC/linux-server-admin-bot/blob/main/assets/linux-server-admin-bot.png)

To set this image as your bot's profile picture:
1. Download the image from the link above
2. Open [@BotFather](https://t.me/botfather) on Telegram
3. Send `/setuserpic`
4. Select your bot
5. Upload the downloaded image

## 🧪 Development

### Local Setup

1. **Create virtual environment**
```bash
python -m venv venv
source venv/bin/activate  # Linux/Mac
# or
venv\Scripts\activate  # Windows
```

2. **Install dependencies**
```bash
pip install -r requirements-dev.txt
```

3. **Run locally**
```bash
python main.py
```

### Running Tests

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=bot --cov-report=html

# Run specific test file
pytest tests/test_system_monitor.py
```

### Code Quality

```bash
# Format code
black .

# Lint code
ruff check .

# Type checking
mypy bot/ config/
```

## 🐛 Troubleshooting

### Bot doesn't respond
- Check logs: `docker compose logs -f`
- Verify bot token is correct
- Ensure your user ID is in `TELEGRAM_ALLOWED_USER_IDS`

### High memory usage
- Adjust resource limits in `docker-compose.yml`
- Increase alert check interval

### Temperature sensors not working
- Install `lm-sensors`: `sudo apt install lm-sensors`
- Run sensor detection: `sudo sensors-detect`

## 🤝 Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/AmazingFeature`)
3. Commit your changes (`git commit -m 'Add some AmazingFeature'`)
4. Push to the branch (`git push origin feature/AmazingFeature`)
5. Open a Pull Request

## 🙏 Acknowledgments

- [python-telegram-bot](https://github.com/python-telegram-bot/python-telegram-bot) - Telegram Bot framework
- [psutil](https://github.com/giampaolo/psutil) - System monitoring
- [docker-py](https://github.com/docker/docker-py) - Docker SDK for Python

## 📧 Support

For support, open an issue on GitHub.

## 📝 License

This project is licensed under the Apache License 2.0 - see the [LICENSE](LICENSE) file for details.

---

Made with ❤️ for system administrators

<p align="left">
  <sub>100% built with GitHub Copilot (Claude Opus 4.5)</sub><br>
  <sub>Arturo Carretero Calvo — 2026</sub>
</p>