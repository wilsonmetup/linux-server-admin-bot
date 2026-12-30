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
- CPU and memory of each container against its own limits (95% and 70% by default)
- Container out of memory: the cause, its state and the last log lines, with secrets hidden
- Processes killed by the kernel for lack of memory, at most one message per hour
- Messages are sent again when Telegram was unreachable
- `/silenzia 60` holds the alerts, for example during a deploy; it only affects the bot's own messages

The bot writes in Italian; all its texts are in `bot/texts.py`.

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

## 🏗️ Architecture

```
linux-server-admin-bot/
├── bot/
│   ├── texts.py              # Everything the bot writes
│   ├── screens.py            # What each command and button shows
│   ├── handlers/             # Commands and buttons
│   ├── services/             # System, Docker, alerts, outgoing messages
│   ├── monitors/             # Periodic checks
│   ├── models/               # Data models
│   └── utils/                # Authorization, rate limiting, keyboards
├── config/                   # Configuration
│   ├── settings.py           # Pydantic settings
│   ├── constants.py          # Constants and enums
│   └── logger.py             # Logging setup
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
| `CONTAINER_MEMORY_ALERT_THRESHOLD` | Memory given to a container, file cache excluded, alert threshold (%) | ❌ No | 70 |
| `ALERT_CHECK_INTERVAL` | Alert check interval (seconds) | ❌ No | 300 |
| `ALERT_CONFIRM_CHECKS` | Checks in a row to start or end an alert | ❌ No | 2 |
| `RATE_LIMIT_CALLS` | Max calls per period, buttons included | ❌ No | 30 |
| `RATE_LIMIT_PERIOD` | Rate limit period (seconds) | ❌ No | 60 |
| `DOCKER_GID` | Group that owns the Docker socket (`setup.sh` writes it) | ✅ Yes | - |
| `TZ` | Time zone of dates | ❌ No | Europe/Rome |
| `LOG_LEVEL` | Logging level | ❌ No | INFO |

### Docker Access

The bot has one volume, `bot-data`, with the silence and the killed processes counter, and reads `/sys/fs/cgroup` of the host (read only) for the limits of the containers. Only `docker-proxy` mounts the Docker socket, on an internal network that nothing else uses.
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