"""
Everything the bot writes in chat, in Italian and in Telegram HTML. Values from outside go through escape().
"""
import time
from datetime import datetime
from html import escape
from typing import TYPE_CHECKING, Iterable, List, Optional

from bot.models import Alert, CPUMetrics, DiskMetrics, MemoryMetrics, SystemStatus
from bot.services.container_monitor import ContainerLoad, MemoryReading
from config.constants import AlertType

if TYPE_CHECKING:
    from bot.monitors.oom_watcher import OomReport

COMMANDS = {
    "start": "🚀 Menu principale",
    "app": "📱 Mini App con i grafici",
    "status": "📊 Riepilogo del server",
    "cpu": "🖥️ Processore",
    "memory": "💾 Memoria",
    "disk": "💿 Disco",
    "temp": "🌡️ Temperatura",
    "uptime": "🕐 Da quanto è acceso",
    "docker": "🐳 Container Docker (sola lettura)",
    "alerts": "🔔 Soglie e avvisi aperti",
    "silenzia": "🔕 Ferma gli avvisi per un po'",
    "author": "👨‍💻 Autore del bot",
    "help": "❓ Aiuto",
}

GENERIC_ERROR = "❌ Qualcosa è andato storto. I dettagli sono nel log del bot."
UNKNOWN_ACTION = "Comando non riconosciuto. Scrivi /start per aprire il menu."
WELCOME = "🚀 <b>Linux Server Admin Bot</b>\n\nCosa vuoi vedere?"
APP = "📱 <b>Mini App</b>\n\nSituazione, container e grafici, in sola lettura."
APP_OFF = "📱 <b>Mini App</b>\n\nNon è ancora configurata: manca il suo indirizzo (<code>WEBAPP_URL</code>)."
APP_MENU = "Monitor"
SILENCE_USAGE = (
    "🔕 <b>Fermare gli avvisi</b>\n\n"
    "Scrivi la durata in minuti o in ore:\n"
    "<code>/silenzia 60</code>\n<code>/silenzia 2h</code>\n"
    "<code>/silenzia 0</code> riattiva gli avvisi\n\n"
    "Al massimo 24 ore. Ferma solo i messaggi del bot, non tocca il server."
)
SILENCE_OFF = "🔔 Avvisi riattivati. Fra poco arriva il riepilogo dei problemi aperti."
NO_TEMPERATURE = (
    "🌡️ <b>Temperatura</b>\n\nNessun sensore trovato. È normale su un server virtuale."
)
DOCKER_DOWN = (
    "🐳 <b>Docker</b>\n\n⚠️ Docker non risponde. Non vuol dire che i container siano fermi: "
    "se il server è sotto carico può essere solo lento. Riprova fra poco."
)
CONTAINER_NOT_FOUND = "❌ Questo container non c'è più: forse è stato ricreato."
AUTHOR = (
    "👨‍💻 <b>Autore</b>\n\nArturo Carretero Calvo\n"
    '<a href="https://github.com/ArtCC">github.com/ArtCC</a>\n\n'
    "Creato con GitHub Copilot (Claude Opus 4.5)\n"
    "Licenza Apache 2.0, versione modificata"
)

_METRICS = {
    AlertType.CPU: ("CPU alta", "CPU tornata normale", "CPU"),
    AlertType.MEMORY: ("Memoria alta", "Memoria tornata normale", "Memoria"),
    AlertType.DISK: ("Disco quasi pieno", "Disco tornato normale", "Disco"),
    AlertType.CONTAINER_CPU: ("CPU alta", "CPU tornata normale", "CPU di un container"),
    AlertType.CONTAINER_MEMORY: ("Memoria alta", "Memoria tornata normale", "Memoria di un container"),
}
_STATUS = {
    "running": ("🟢", "acceso"),
    "restarting": ("🔄", "in riavvio"),
    "paused": ("⏸️", "in pausa"),
    "created": ("📦", "creato, mai avviato"),
    "exited": ("🔴", "fermo"),
    "dead": ("💀", "non recuperabile"),
}
CONTAINER_OFF = "il container non è più acceso"
_LOG_CHARS = 2500
_HEALTH = {"healthy": "sano", "unhealthy": "⚠️ con problemi", "starting": "in avvio"}


def too_many_requests(seconds: int) -> str:
    return f"⚠️ Troppe richieste: riprova fra {seconds} secondi."


def help_text() -> str:
    return "❓ <b>Comandi</b>\n\n" + "\n".join(f"/{name} - {text}" for name, text in COMMANDS.items())


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def _size(value: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024:
            return f"{value:.0f} B" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def _duration(seconds: float) -> str:
    minutes = int(seconds // 60)
    days, hours, minutes = minutes // 1440, minutes % 1440 // 60, minutes % 60
    parts = [_count(days, "giorno", "giorni")] if days else []
    parts += [_count(hours, "ora", "ore")] if hours else []
    return ", ".join(parts + [_count(minutes, "minuto", "minuti")])


def _usage(percent: float, warning: int = 60, critical: int = 80, length: int = 10) -> str:
    filled = min(length, int(percent / 100 * length))
    light = "🔴" if percent >= critical else "🟡" if percent >= warning else "🟢"
    return f"[{'█' * filled}{'░' * (length - filled)}] {percent:.1f}% {light}"


def _hour(moment: datetime) -> str:
    return moment.strftime("%H:%M" if moment.date() == datetime.now().date() else "%d/%m %H:%M")


def status(s: SystemStatus) -> str:
    return (
        "📊 <b>Riepilogo del server</b>\n\n"
        f"🖥️ <b>CPU</b>\n{_usage(s.cpu.percent)}\n\n"
        f"💾 <b>Memoria</b>\n{_usage(s.memory.percent)}\n"
        f"{s.memory.used_gb:.1f} GB su {s.memory.total_gb:.1f} GB\n\n"
        f"💿 <b>Disco</b>\n{_usage(s.disk.percent, 75, 90)}\n"
        f"{s.disk.used_gb:.1f} GB su {s.disk.total_gb:.1f} GB\n\n"
        f"🕐 <b>Acceso da</b> {_duration(s.uptime_seconds)}"
    )


def cpu(m: CPUMetrics) -> str:
    text = f"🖥️ <b>Processore</b>\n\n{_usage(m.percent)}\n\n"
    if m.frequency_current:
        text += f"<b>Frequenza:</b> {m.frequency_current:.0f} MHz\n"
    if m.load_avg:
        text += "<b>Carico (1, 5, 15 minuti):</b> " + ", ".join(f"{load:.2f}" for load in m.load_avg) + "\n"
    cores = "\n".join(f"{i}: {_usage(usage, length=8)}" for i, usage in enumerate(m.per_cpu))
    return f"{text}\n<b>Core ({m.count})</b>\n{cores}"


def memory(m: MemoryMetrics) -> str:
    text = (
        f"💾 <b>Memoria</b>\n\n{_usage(m.percent)}\n\n"
        f"<b>Totale:</b> {_size(m.total)}\n<b>Usata:</b> {_size(m.used)}\n<b>Disponibile:</b> {_size(m.available)}\n"
    )
    if m.swap_total:
        text += f"\n<b>Swap</b>\n{_usage(m.swap_percent)}\n{_size(m.swap_used)} su {_size(m.swap_total)}"
    return text


def disk(m: DiskMetrics) -> str:
    return (
        f"💿 <b>Disco</b>\n\n{_usage(m.percent, 75, 90)}\n\n"
        f"<b>Totale:</b> {_size(m.total)}\n<b>Usato:</b> {_size(m.used)}\n<b>Libero:</b> {_size(m.free)}"
    )


def temperature(sensors: dict) -> str:
    text = "🌡️ <b>Temperatura</b>\n"
    for kind, readings in sensors.items():
        text += f"\n<b>{escape(kind)}</b>\n"
        for r in readings:
            light = "🔴" if r.critical and r.current >= r.critical else "🟡" if r.high and r.current >= r.high else "🟢"
            limit = f" (massimo {r.high:.0f}°C)" if r.high else ""
            text += f"{light} {escape(r.label or 'Sensore')}: {r.current:.1f}°C{limit}\n"
    return text


def uptime(info: dict) -> str:
    return (
        f"🕐 <b>Acceso da</b> {_duration(info['uptime_seconds'])}\n\n"
        f"<b>Ultimo avvio:</b> {info['boot_time'].strftime('%d/%m/%Y %H:%M')}"
    )


def _where(alert: Alert) -> str:
    return f" in {escape(alert.subject)}" if alert.subject else ""


def _problem(alert: Alert) -> str:
    kind = _METRICS[alert.alert_type][2]
    return kind.replace("un container", escape(alert.subject)) if alert.subject else kind


def container_cpu_detail(load: ContainerLoad) -> str:
    cpus = f"{load.cpus:g} CPU"
    given = f"{cpus} dedicate" if load.cpu_limited else f"tutte le {cpus} del server, non ha un limite suo"
    return f"media dall'ultimo controllo, su {given}"


def _memory_use(m) -> str:
    return f"{_size(m.used)} su {_size(m.limit)} " + ("dedicati" if m.limited else "del server, non ha un limite suo")


def container_memory_detail(load: ContainerLoad) -> str:
    return _memory_use(MemoryReading(load.memory_used, load.memory_limit, load.memory_limited, datetime.now()))


def _oom_cause(report: "OomReport") -> str:
    kills, m = report.kills, report.memory
    if kills.own_limit is None:
        return "non determinabile dai contatori di Linux"
    if kills.own_limit:
        limit = f" di {_size(m.limit)}" if m and m.limited else ""
        cause = f"il container ha superato il suo limite{limit}. Non è finita la memoria del server"
    else:
        cause = "è finita la memoria del server, non quella dedicata al container"
    return cause if kills.certain else f"probabilmente {cause}"


def _oom_state(report: "OomReport") -> str:
    if report.state is None:
        return "sconosciuto, Docker non risponde"
    if report.state == "removed":
        return "il container non c'è più"
    if report.state != "running":
        return _STATUS.get(report.state, ("", escape(report.state)))[1]
    return "si è riavviato" if report.restarted else "acceso, è stato chiuso un suo processo interno"


def _seconds_before(report: "OomReport") -> str:
    return f"{_count(max(0, round((report.at - report.memory.at).total_seconds())), 'secondo', 'secondi')} prima"


def container_oom(report: "OomReport") -> str:
    times = f" ({report.times} volte)" if report.times > 1 else ""
    text = (
        f"🔥 <b>Memoria esaurita in {escape(report.name)}</b>{times}\n\n"
        f"<b>Quando:</b> {_hour(report.at)}\n"
        f"<b>Causa:</b> {_oom_cause(report)}\n"
        f"<b>Adesso:</b> {_oom_state(report)}\n"
    )
    if report.memory:
        m = report.memory
        text += f"<b>Ultima lettura:</b> {_memory_use(m)} ({100 * m.used / m.limit:.0f}%), {_seconds_before(report)}\n"
    log = "\n".join(line[:300] for line in report.log)
    log = log.encode("utf-16-le")[-2 * _LOG_CHARS:].decode("utf-16-le", "ignore")
    if not log:
        return text + "\nNessuna riga di log nei 10 minuti prima."
    return f"{text}\n<b>Ultime righe del log</b>\n<pre>{escape(log, quote=False)}</pre>"


def _open_problems(alerts: Iterable[Alert]) -> str:
    return "\n".join(
        f"🔴 {_problem(a)} al {a.percent:.1f}%, dalle {_hour(a.since)}" for a in alerts
    )


def alerts(thresholds: dict, active: List[Alert], silent_until: Optional[float]) -> str:
    text = "🔔 <b>Avvisi</b>\n\n<b>Soglie</b>\n"
    text += "\n".join(f"{_METRICS[kind][2]}: {value}%" for kind, value in thresholds.items())
    text += "\n\n" + (f"<b>Aperti adesso</b>\n{_open_problems(active)}" if active else "✅ Nessun avviso aperto")
    if silent_until and silent_until > time.time():
        text += f"\n\n🔕 Silenzio attivo fino alle {_hour(datetime.fromtimestamp(silent_until))}"
    return text


def alert_started(alert: Alert) -> str:
    icon = "🔴" if alert.percent > 95 else "⚠️"
    detail = f" ({escape(alert.detail)})" if alert.detail else ""
    return (
        f"{icon} <b>{_METRICS[alert.alert_type][0]}{_where(alert)}: {alert.percent:.1f}%</b>{detail}\n\n"
        f"Sopra la soglia ({alert.threshold:.0f}%) dalle {_hour(alert.since)}. Ti scrivo quando rientra."
    )


def alert_ended(alert: Alert) -> str:
    lasted = _duration((alert.resolved - alert.since).total_seconds())
    value = CONTAINER_OFF if alert.detail == CONTAINER_OFF else f"{alert.percent:.1f}%"
    return f"✅ <b>{_METRICS[alert.alert_type][1]}{_where(alert)}: {value}</b>\n\nÈ durato {lasted}."


def oom_kills(number: int, containers: Iterable[str] = ()) -> str:
    names = ", ".join(map(escape, containers))
    return (
        f"🔥 <b>Memoria esaurita: {_count(number, 'processo ucciso', 'processi uccisi')}</b>\n\n"
        "Linux chiude processi quando la memoria finisce. Il container può risultare acceso lo stesso."
        + (f"\n\n<b>Container coinvolti:</b> {names}" if names else "")
    )


def silence_on(until: float) -> str:
    return f"🔕 Avvisi in silenzio fino alle {_hour(datetime.fromtimestamp(until))}.\n<code>/silenzia 0</code> per riattivarli prima."


def silence_over(active: List[Alert]) -> str:
    return "🔔 <b>Silenzio terminato</b>\n\n" + (_open_problems(active) or "✅ Nessun problema aperto")


def project_name(name: str) -> str:
    return name or "Altri container"


def docker_menu(running: int, stopped: int, total: int) -> str:
    return f"🐳 <b>Docker</b>\n\n🟢 {running} accesi\n🔴 {stopped} fermi\n📦 {total} in tutto\n\nScegli un progetto:"


def project(name: str, running: int, total: int) -> str:
    return f"📁 <b>{escape(project_name(name))}</b>\n\n{running} accesi su {total}. Scegli un container:"


def status_icon(state: str) -> str:
    return _STATUS.get(state, ("❓", ""))[0]


def container(c) -> str:
    icon, state = _STATUS.get(c.status, ("❓", escape(c.status)))
    rows = [
        ("Stato", state),
        ("Salute", _HEALTH.get(c.health)),
        ("Docker dice", c.uptime and f"<code>{escape(c.uptime)}</code>"),
        ("Immagine", f"<code>{escape(c.image[:60])}</code>"),
        ("Creato", c.created),
        ("IP", c.ip_address and f"<code>{escape(c.ip_address)}</code>"),
        ("Porte", c.ports and escape(c.ports)),
        ("CPU", None if c.cpu_percent is None else f"{c.cpu_percent:.1f}%"),
        ("Memoria", None if c.memory_mb is None
         else f"{c.memory_mb:.1f} / {c.memory_limit_mb:.0f} MB ({c.memory_percent:.1f}%)"),
        ("Rete", c.network and f"ricevuti {_size(c.network[0])}, inviati {_size(c.network[1])}"),
        ("Disco", c.disk and f"letti {_size(c.disk[0])}, scritti {_size(c.disk[1])}"),
        ("Processi", c.processes),
    ]
    return f"{icon} <b>{escape(c.name)}</b>\n\n" + "\n".join(f"<b>{k}:</b> {v}" for k, v in rows if v is not None)
