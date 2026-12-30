"""
Inline keyboard layouts for the bot.
"""
from typing import List

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

from bot import texts


def _keyboard(*rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton(text, callback_data=data) for text, data in row] for row in rows])


def get_main_menu_keyboard() -> InlineKeyboardMarkup:
    return _keyboard(
        [("📊 Riepilogo", "cmd_status")],
        [("🖥️ CPU", "cmd_cpu"), ("💾 Memoria", "cmd_memory")],
        [("💿 Disco", "cmd_disk"), ("🌡️ Temperatura", "cmd_temp")],
        [("🕐 Acceso da", "cmd_uptime"), ("🐳 Docker", "cmd_docker")],
        [("🔔 Avvisi", "cmd_alerts"), ("❓ Aiuto", "cmd_help")],
    )


def get_back_to_main_keyboard() -> InlineKeyboardMarkup:
    return _keyboard([("🏠 Menu", "menu_main")])


def get_app_keyboard(url: str) -> InlineKeyboardMarkup:
    menu = _keyboard([("🏠 Menu", "menu_main")]).inline_keyboard
    return InlineKeyboardMarkup([[InlineKeyboardButton("📱 Apri la Mini App", web_app=WebAppInfo(url))], *menu])


def get_docker_menu_keyboard(projects: List) -> InlineKeyboardMarkup:
    return _keyboard(
        *[
            [(f"📁 {texts.project_name(p.name)} ({p.running} su {len(p.containers)})", f"docker_project|{p.key}|0")]
            for p in projects
        ],
        [("🔄 Aggiorna", "cmd_docker"), ("🏠 Menu", "menu_main")],
    )


def get_docker_retry_keyboard(data: str) -> InlineKeyboardMarkup:
    return _keyboard([("🔄 Riprova", data)], [("🏠 Menu", "menu_main")])


def get_container_list_keyboard(containers: List, key: str, page: int, total_pages: int) -> InlineKeyboardMarkup:
    """Containers of a project page, two per row."""
    buttons = [(f"{texts.status_icon(c.status)} {c.name}", f"docker_detail|{c.short_id}") for c in containers]
    pages = []
    if page > 0:
        pages.append(("◀️", f"docker_project|{key}|{page - 1}"))
    if total_pages > 1:
        pages.append((f"{page + 1} di {total_pages}", "noop"))
    if page < total_pages - 1:
        pages.append(("▶️", f"docker_project|{key}|{page + 1}"))
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    return _keyboard(*rows, *([pages] if pages else []), [("⬅️ Progetti", "cmd_docker"), ("🏠 Menu", "menu_main")])


def get_container_detail_keyboard(container_id: str, key: str) -> InlineKeyboardMarkup:
    return _keyboard(
        [("🔄 Aggiorna", f"docker_detail|{container_id}")],
        [("⬅️ Container", f"docker_project|{key}|0")],
        [("🐳 Progetti", "cmd_docker"), ("🏠 Menu", "menu_main")],
    )
