# ============================================================
# main.py — Risen Solo Bot | aiogram 3.x | Python 3.13
# ============================================================
import asyncio
import logging
import os
import random
import time
import traceback
import math
from html import escape
from datetime import datetime, date
from io import BytesIO

from aiogram import Bot, Dispatcher, F, Router
from aiogram.enums import ChatType, ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BotCommand, CallbackQuery, InlineKeyboardButton,
    InlineKeyboardMarkup, KeyboardButton, Message,
    ReplyKeyboardMarkup, ReplyKeyboardRemove, BufferedInputFile,
)
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError

import db
import game_data as gd
from config import load_settings

# ─────────────────────────────────────────────
#  ЛОГИРОВАНИЕ
# ─────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("risen_solo")

# ─────────────────────────────────────────────
#  КОНСТАНТЫ
# ─────────────────────────────────────────────
SUPER_ADMINS: set[int] = {1406546170, 8256752341}

ADMIN_ROLES: dict[int, str] = {
    1: "тестер",
    2: "мл. админ",
    3: "ст. админ",
    4: "зам создателя",
    5: "создатель",
}

VIP_NAMES: dict[int, str] = {
    0: "Нет",
    1: "[E] Пробужденный",
    2: "[C] Следопыт",
    3: "[A] Мастер",
    4: "[S] Превосходный",
    5: "[👑] Monarch",
}

VIP_COSTS: dict[int, int] = {
    1: 199, 2: 499, 3: 899, 4: 1299, 5: 9999,
}

SEP = "···························"
SEP_BAR = "▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰"
INVISIBLE_TEXT = "\u2063"

SHARD_WEIGHTS = [70, 18, 8, 3, 1]

DUNGEON_MODES = ["tomb", "grot", "greed", "chaos"]
DUNGEON_MODE_NAMES = {
    "tomb": "🪦 Гробница",
    "grot": "🕳 Грот",
    "greed": "💰 Жадность",
    "chaos": "🌪 Хаос",
}

DUNGEON_REWARD_DESC = {
    "tomb": "осколки колец",
    "grot": "магические монеты",
    "greed": "x2 золото с боссов",
    "chaos": "хаос (осколки или маг. монеты)",
}

CASINO_COLORS = ["⚪", "🟢", "🔵", "🟣", "🔴"]
CASINO_COLOR_NAMES = {
    "⚪": "белый",
    "🟢": "зеленый",
    "🔵": "синий",
    "🟣": "фиолетовый",
    "🔴": "красный",
}


# День недели → режим данжа
def _today_dungeon_mode() -> str:
    wd = date.today().weekday()  # 0=пн,1=вт,2=ср,3=чт,4=пт,5=сб,6=вс
    if wd in (0, 3):
        return "tomb"
    if wd in (1, 4):
        return "grot"
    if wd == 2:
        return "greed"
    return "chaos"


def _normalize_color_token(token: str) -> str:
    """Приводит ввод цвета к одному из 5 emoji казино."""
    t = (token or "").strip().lower().replace("️", "")
    if t in CASINO_COLORS:
        return t
    aliases = {
        "белый": "⚪", "white": "⚪",
        "зеленый": "🟢", "зелёный": "🟢", "green": "🟢",
        "синий": "🔵", "blue": "🔵",
        "фиолетовый": "🟣", "purple": "🟣",
        "красный": "🔴", "red": "🔴",
    }
    return aliases.get(t, "")


# ─────────────────────────────────────────────
#  ГЛОБАЛЬНОЕ СОСТОЯНИЕ
# ─────────────────────────────────────────────
GROUP_CLEANED: set[int] = set()


class BattleState:
    __slots__ = ("user_id", "arena", "boss_idx", "boss_hp", "boss_max_hp",
                 "player_hp", "player_max_hp", "last_regen", "msg_id", "chat_id")

    def __init__(self, user_id, arena, boss_idx, boss_hp, boss_max_hp,
                 player_hp, player_max_hp, msg_id, chat_id):
        self.user_id = user_id
        self.arena = arena
        self.boss_idx = boss_idx
        self.boss_hp = boss_hp
        self.boss_max_hp = boss_max_hp
        self.player_hp = player_hp
        self.player_max_hp = player_max_hp
        self.last_regen = time.time()
        self.msg_id = msg_id
        self.chat_id = chat_id


class DungeonState:
    __slots__ = ("user_id", "mode", "wave", "max_waves", "gold", "magic",
                 "shards", "started_at", "enemy_hp", "enemy_max_hp",
                 "enemy_atk", "msg_id", "chat_id", "arena", "note")

    def __init__(self, user_id, mode, arena, msg_id, chat_id):
        self.user_id = user_id
        self.mode = mode
        self.arena = arena
        self.wave = 0
        self.max_waves = 50
        self.gold = 0
        self.magic = 0
        self.shards: dict[int, int] = {}
        self.started_at = time.time()
        self.msg_id = msg_id
        self.chat_id = chat_id
        self.note = ""
        self.enemy_hp = 0
        self.enemy_max_hp = 0
        self.enemy_atk = 0


ACTIVE_BATTLES: dict[int, BattleState] = {}
ACTIVE_BATTLES_BY_MSG: dict[tuple[int, int], int] = {}
ACTIVE_DUNGEONS: dict[int, DungeonState] = {}
ACTIVE_DUNGEONS_BY_MSG: dict[tuple[int, int], int] = {}
ADMIN_CTX: dict[int, dict] = {}
PROMO_CTX: dict[int, dict] = {}
DUNGEON_LOCKS: dict[int, float] = {}
JINN_PREALERT_SENT: set[tuple[int, str, int]] = set()
JINN_FORCED_UNTIL: int = 0
NICK_PENDING: set[int] = set()


# ─────────────────────────────────────────────
#  ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ─────────────────────────────────────────────
def fmt_num(v) -> str:
    if isinstance(v, float):
        s = f"{v:,.2f}".replace(",", " ").rstrip("0").rstrip(".")
        return s
    return f"{int(v):,}".replace(",", " ")


def _row_get(row, key: str, default=0):
    """Безопасное чтение ключа из sqlite3.Row или dict-подобных объектов."""
    try:
        return row[key]
    except Exception:
        return default


def _is_dev_mode() -> bool:
    val = os.getenv("DEV_MODE", "").strip().lower()
    return val in ("1", "true", "yes")


def _is_creator(u) -> bool:
    if u is None:
        return False
    return int(u["tg_id"]) in SUPER_ADMINS or int(u["admin_role"]) == 5


def _is_admin(u) -> bool:
    if u is None:
        return False
    return int(u["tg_id"]) in SUPER_ADMINS or int(u["admin_role"]) >= 1


def _can_moderate(u) -> bool:
    return _is_creator(u)


def _display_name(u) -> str:
    nick = str(u["nickname"] or "").strip()
    if nick:
        return nick
    uname = str(u["username"] or "").strip()
    return uname if uname else f"id{u['tg_id']}"


def _ring_bonus_mult(u) -> float:
    pct = gd.RING_BONUS_PCT.get(int(u["active_ring_level"] or 0), 0)
    return 1.0 + pct / 100.0


def _aura_gold_mult(u) -> float:
    return 1.5 if str(u["active_aura"] or "") == "fortune" else 1.0


def _vip_gold_mult(u) -> float:
    vip = int(u["vip_lvl"] or 0)
    return {1: 1.1, 2: 1.25, 3: 1.5, 4: 2.0, 5: 3.0}.get(vip, 1.0)


def _vip_dmg_mult(u) -> float:
    vip = int(u["vip_lvl"] or 0)
    return {1: 1.05, 2: 1.0, 3: 1.15, 4: 1.3, 5: 1.3}.get(vip, 1.0)


def _aura_power_mult(u) -> float:
    return 1.3 if str(u["active_aura"] or "") == "master" else 1.0


def _aura_hunter(u) -> bool:
    return str(u["active_aura"] or "") == "hunter"


def _aura_regen_bonus(u, base_regen: int) -> int:
    if str(u["active_aura"] or "") == "regen":
        return base_regen + max(1, int(u["hp_boost"] or 0) // 20)
    return base_regen


def _aura_wrath(u) -> float:
    return 1.5 if str(u["active_aura"] or "") == "wrath" else 1.0


def _player_weapon_bonus(u) -> int:
    return db.inventory_equipped_bonus(int(u["tg_id"]), "weapon")


def _player_pet_bonus(u) -> int:
    return db.inventory_equipped_bonus(int(u["tg_id"]), "pet")


def _calc_player_damage(u) -> int:
    wb = _player_weapon_bonus(u)
    power = int(u["power"] or 0)
    rebirth_mult = float(u["rebirth_mult"] or 1.0)
    dmg = int((15 + wb) * (1 + math.sqrt(power) / 100) * rebirth_mult)
    dmg = int(dmg * _aura_wrath(u))
    dmg = int(dmg * _vip_dmg_mult(u))
    return max(1, dmg)


def _calc_player_max_hp(u) -> int:
    arena = int(u["arena"] or 1)
    pet_bonus = _player_pet_bonus(u)
    rebirth_count = int(u["rebirth_count"] or 0)
    hp_boost = int(u["hp_boost"] or 0)
    base = max(1, 100 + arena * 50 + pet_bonus * 5 + rebirth_count * 100)
    return base + hp_boost


def _calc_regen(u) -> int:
    arena = int(u["arena"] or 1)
    pet_bonus = _player_pet_bonus(u)
    max_hp = _calc_player_max_hp(u)
    regen = max(2, int(max_hp * 0.01) + arena + pet_bonus // 35)
    regen = _aura_regen_bonus(u, regen)
    return regen


def _jinn_open_for_user(u) -> bool:
    global JINN_FORCED_UNTIL
    now = int(time.time())
    if int(u["vip_lvl"] or 0) >= 5:
        return True
    if JINN_FORCED_UNTIL > now:
        return True
    day_key = date.today().isoformat()
    hour = db.ensure_trader_hour(int(u["tg_id"]), day_key)
    if hour < 0:
        return False
    cur_hour = datetime.now().hour
    return cur_hour == hour


def _sell_price(bonus: int, level: int, qty: int) -> int:
    if bonus <= 6:
        arena_ref, pct = 1, 0.12
    elif bonus <= 35:
        arena_ref, pct = 2, 0.10
    elif bonus <= 130:
        arena_ref, pct = 3, 0.08
    elif bonus <= 500:
        arena_ref, pct = 4, 0.06
    else:
        arena_ref, pct = 5, 0.05
    base_price = gd.get_weapon_price(arena_ref)
    lvl_mult = {1: 1.0, 2: 2.5, 3: 6.0}.get(level, 1.0)
    return max(1, int(base_price * pct * lvl_mult * qty))


def _case_price(arena: int) -> int:
    return int(gd.get_weapon_price(arena) * 1.2)


def _train_duration_secs(u) -> int:
    vip = int(u["vip_lvl"] or 0)
    bonus_hours = {1: 1, 2: 2, 3: 5, 4: 5, 5: 5}.get(vip, 0)
    return (1 + bonus_hours) * 3600


def _max_case_open_count(u) -> int:
    vip = int(u["vip_lvl"] or 0)
    return {
        0: 20,
        1: 50,
        2: 100,
        3: 500,
        4: 1000,
        5: 10000,
    }.get(vip, 20)


async def _safe_edit(msg: Message, text: str, reply_markup=None, parse_mode=None):
    try:
        await msg.edit_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e).lower():
            log.warning(f"edit error: {e}")
    except Exception as e:
        log.warning(f"safe_edit error: {e}")


async def _safe_edit_cb(cb: CallbackQuery, text: str, reply_markup=None, parse_mode=None):
    try:
        await cb.message.edit_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e).lower():
            log.warning(f"edit_cb error: {e}")
    except Exception as e:
        log.warning(f"safe_edit_cb error: {e}")


async def _switch_keyboard(message: Message, kb: ReplyKeyboardMarkup):
    """Переключает reply-клавиатуру стабильным способом."""
    # Для ReplyKeyboard Telegram требует отправить сообщение.
    # Не удаляем его: в некоторых клиентах это сворачивает клавиатуру обратно.
    await message.answer("Открыто меню.", reply_markup=kb)


# ─────────────────────────────────────────────
#  КЛАВИАТУРЫ
# ─────────────────────────────────────────────
def main_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="Профиль"),
                KeyboardButton(text="Тренировка"),
                KeyboardButton(text="Кейсы"),
                KeyboardButton(text="Меню"),
            ],
        ],
        resize_keyboard=True,
        one_time_keyboard=False,
    )


def menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Инвентарь"), KeyboardButton(text="Синтез"), KeyboardButton(text="Боссы")],
            [KeyboardButton(text="Данж"), KeyboardButton(text="Крафт"), KeyboardButton(text="Экипировка")],
            [KeyboardButton(text="Ивент"), KeyboardButton(text="Помощь"), KeyboardButton(text="Казино")],
            [KeyboardButton(text="Миры")],
            [KeyboardButton(text="Донат")],
            [KeyboardButton(text="Ежедневный бонус"), KeyboardButton(text="Арена"), KeyboardButton(text="Ребёрт")],
            [KeyboardButton(text="Назад")],
        ],
        resize_keyboard=True,
        one_time_keyboard=False,
    )


def remove_kb() -> ReplyKeyboardRemove:
    return ReplyKeyboardRemove()


# ─────────────────────────────────────────────
#  ФОРМАТИРОВАНИЕ ПРОФИЛЯ
# ─────────────────────────────────────────────
def _profile_text(u, is_admin_view: bool = False) -> str:
    tg_id = int(u["tg_id"])
    nick = _display_name(u)
    rank_name = gd.RANKS[min(int(u["rank_idx"] or 0), len(gd.RANKS) - 1)]
    rebirth_count = int(u["rebirth_count"] or 0)
    rebirth_mult = float(u["rebirth_mult"] or 1.0)
    arena = int(u["arena"] or 1)
    coins = int(u["coins"] or 0)
    magic_coins = int(u["magic_coins"] or 0)
    essence = int(u["essence"] or 0)
    vip_lvl = int(u["vip_lvl"] or 0)
    power = int(u["power"] or 0)
    active_ring = int(u["active_ring_level"] or 0)
    active_aura = str(u["active_aura"] or "")
    hp_boost = int(u["hp_boost"] or 0)
    total_kills = int(u["total_boss_kills"] or 0)
    admin_role = int(u["admin_role"] or 0)
    profile_note = str(u["profile_note"] or "").strip()
    created_at = int(u["created_at"] or 0)
    cur_hp_field = _calc_player_max_hp(u)
    base_hp = max(1, 100 + arena * 50 + _player_pet_bonus(u) * 5 + rebirth_count * 100)

    weapon_bonus = _player_weapon_bonus(u)
    pet_bonus = _player_pet_bonus(u)
    damage = _calc_player_damage(u)
    hp = _calc_player_max_hp(u)

    eq_w_id = int(u["equipped_weapon_id"] or 0)
    eq_p_id = int(u["equipped_pet_id"] or 0)
    w_item = db.get_inventory_item(tg_id, eq_w_id) if eq_w_id else None
    p_item = db.get_inventory_item(tg_id, eq_p_id) if eq_p_id else None
    weapon_name = gd.get_weapon_name(weapon_bonus) if weapon_bonus > 0 else "Нет"
    pet_name = gd.get_pet_name(pet_bonus, arena) if pet_bonus > 0 else "Нет"

    ring_name = gd.RING_NAMES.get(active_ring, "Нет кольца")
    aura_name = gd.AURA_CATALOG[active_aura]["name"] if active_aura in gd.AURA_CATALOG else "Нет ауры"
    vip_name = VIP_NAMES.get(vip_lvl, "Нет")

    reg_str = datetime.fromtimestamp(created_at).strftime("%d.%m.%Y") if created_at else "—"

    lines = ["👤 Профиль", SEP]
    if profile_note:
        lines.append(profile_note)
        lines.append(SEP)
    if admin_role > 0 or tg_id in SUPER_ADMINS:
        lines.append("👑АДМИНИСТРАЦИЯ ПРОЕКТА")
        role_str = ADMIN_ROLES.get(admin_role, "")
        if tg_id in SUPER_ADMINS and admin_role == 0:
            role_str = "создатель"
        if role_str:
            lines.append(f"└ {role_str}")
        lines.append("")
    lines += [
        f"🏷 | Ник в боте: {nick}",
        f"🏅 | Ранг: {rank_name} ({rebirth_count} | x{rebirth_mult:.2f})",
        f"⭐ | Уровень: {arena + rebirth_count}",
        "",
        f"🪙 | Монеты: {fmt_num(coins)}",
        f"🔯 | Маг. монеты: {fmt_num(magic_coins)}",
        f"💠 | Эссенция тьмы: {fmt_num(essence)}",
        f"🌟 | Привилегия: {vip_name}",
        f"⚙️ | Мощность: {fmt_num(power)}",
        f"💍 | Кольцо: {ring_name}",
        f"✨ | Аура: {aura_name}",
        "",
        f"🗡 | Оружие: {weapon_name}",
        f"🐾 | Питомец: {pet_name}",
        f"💢 | Урон: {fmt_num(damage)} | ❤️ ХП: {fmt_num(hp)}",
        f"❤️ | Текущий HP: {fmt_num(cur_hp_field)} | Базовый HP: {fmt_num(base_hp)}",
        "",
        f"☠ | Убито боссов: {fmt_num(total_kills)}",
        f"🗓 | Дата регистрации: {reg_str}",
        SEP,
    ]
    if is_admin_view:
        lines.append(f"🆔 TG ID: {tg_id}")
        lines.append(f"🚫 Бан: {'Да' if int(u['banned'] or 0) else 'Нет'}")
        muted = int(u["muted_until"] or 0)
        if muted > time.time():
            mins = int((muted - time.time()) / 60)
            lines.append(f"🔇 Мут: {mins} мин.")
    return "\n".join(lines)


# ─────────────────────────────────────────────
#  ТЕКСТ КЕЙСОВ
# ─────────────────────────────────────────────
def _cases_text(u) -> str:
    nick = _display_name(u)
    arena = int(u["arena"] or 1)
    max_open = _max_case_open_count(u)
    lines = [f"📦 Кейсы игрока {nick}", SEP]
    lines.append(f"📦 | {u['afk_common']} шт. (Обычные)")
    lines.append(f"🔮 | {u['afk_rare']} шт. (Редкие)")
    lines.append(f"💎 | {u['afk_epic']} шт. (Эпические)")
    lines.append(f"🔱 | {u['afk_legendary']} шт. (Легендарные)")
    lines.append(f"🌌 | {u['afk_mythic']} шт. (Мифические)")
    lines.append(SEP)
    for a in range(1, gd.max_arena() + 1):
        wc = int(u[f"weapon_cases_a{a}"] or 0)
        pc = int(u[f"pet_cases_a{a}"] or 0)
        if wc or pc or a <= arena:
            lines.append(f"🎫 Кейсы оружия (Арена {a}): {wc} шт.")
            lines.append(f"🐾 Кейсы питомцев (Арена {a}): {pc} шт.")
    lines.append(SEP)
    lines.append("Открыть: отк об/ред/эп/лег/мифч [кол], отк коN [кол], отк кпN [кол] (N=1..15)")
    lines.append(f"Лимит за одно открытие: {max_open}")
    return "\n".join(lines)


# ─────────────────────────────────────────────
#  ТЕКСТ ИНВЕНТАРЯ
# ─────────────────────────────────────────────
def _inventory_text(u) -> str:
    tg_id = int(u["tg_id"])
    items = db.inventory_list(tg_id, limit=500)
    eq_w = int(u["equipped_weapon_id"] or 0)
    eq_p = int(u["equipped_pet_id"] or 0)

    shard_lines = []
    for i in range(1, 6):
        cnt = int(u[f"shard_{i}"] or 0)
        if cnt > 0:
            shard_lines.append(f"• {gd.SHARD_NAMES[i]} x{cnt}")

    lines = ["🎒 Инвентарь:"]
    if shard_lines:
        lines.append("🧩 Осколки:")
        lines.extend(shard_lines)
        lines.append("")

    if not items:
        lines.append("Инвентарь пуст.")
    else:
        for it in items:
            icon = "🗡" if it["type"] == "weapon" else "🐾"
            marker = ""
            if it["in_bank"]:
                marker = " [В БАНКЕ]"
            elif it["type"] == "weapon" and it["id"] == eq_w:
                marker = " [ОДЕТО: оружие]"
            elif it["type"] == "pet" and it["id"] == eq_p:
                marker = " [ОДЕТО: питомец]"
            lines.append(
                f"{icon} ID {it['id']} | {it['name']} | L{it['level']} | +{it['bonus']} | x{it['count']}{marker}"
            )

    lines += [
        "",
        "Продажа: прод [id] [кол-во]",
        "Массовая продажа: сел о | сел п",
        "Банк: банк | банк положить [id] | банк снять [id]",
        "Экип: одеть оружие [id] | одеть пета [id]",
    ]
    return "\n".join(lines)


# ─────────────────────────────────────────────
#  ТЕКСТ ЭКИПИРОВКИ
# ─────────────────────────────────────────────
def _loadout_text(u) -> str:
    active_ring = int(u["active_ring_level"] or 0)
    active_aura = str(u["active_aura"] or "")
    ring_level = int(u["ring_level"] or 0)

    ring_name = gd.RING_NAMES.get(active_ring, "Нет кольца")
    aura_name = gd.AURA_CATALOG[active_aura]["name"] if active_aura in gd.AURA_CATALOG else "Нет ауры"

    avail_rings = [gd.RING_NAMES.get(i, "") for i in range(1, ring_level + 1)]
    avail_auras = []
    for key, data in gd.AURA_CATALOG.items():
        if int(_row_get(u, f"aura_{key}", 0) or 0):
            avail_auras.append(data["name"])

    lines = [
        "🧩 Экипировка",
        SEP,
        f"💍 Активное кольцо: {ring_name}",
        f"✨ Активная аура: {aura_name}",
        SEP,
        f"💍 Доступные кольца: {', '.join(avail_rings) if avail_rings else 'Нет'}",
        f"✨ Доступные ауры: {', '.join(avail_auras) if avail_auras else 'Нет'}",
        SEP,
        "Команда: экип",
    ]
    return "\n".join(lines)


def _loadout_kb(u) -> InlineKeyboardMarkup:
    ring_level = int(u["ring_level"] or 0)

    rows = []
    ring_row1 = [InlineKeyboardButton(text="💍 Без", callback_data="ring:0")]
    for i in range(1, min(ring_level, 3) + 1):
        ring_row1.append(InlineKeyboardButton(text=f"💍 {i}", callback_data=f"ring:{i}"))
    rows.append(ring_row1)

    if ring_level >= 4:
        ring_row2 = []
        for i in range(4, ring_level + 1):
            ring_row2.append(InlineKeyboardButton(text=f"💍 {i}", callback_data=f"ring:{i}"))
        if ring_row2:
            rows.append(ring_row2)

    rows.append([
        InlineKeyboardButton(text="✨ Без", callback_data="aura:"),
        InlineKeyboardButton(text="✨ Реген", callback_data="aura:regen"),
    ])
    rows.append([
        InlineKeyboardButton(text="🍀 Фортуна", callback_data="aura:fortune"),
        InlineKeyboardButton(text="⚙️ Мастер", callback_data="aura:master"),
    ])
    rows.append([
        InlineKeyboardButton(text="🎯 Ловец", callback_data="aura:hunter"),
        InlineKeyboardButton(text="💀 Гнев", callback_data="aura:wrath"),
    ])
    rows.append([InlineKeyboardButton(text="⚡ Одеть лучшее", callback_data="loadout:best")])
    rows.append([
        InlineKeyboardButton(text="🔄 Обновить", callback_data="loadout:refresh"),
        InlineKeyboardButton(text="✖ Закрыть", callback_data="loadout:close"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ─────────────────────────────────────────────
#  ТЕКСТ ПОМОЩИ
# ─────────────────────────────────────────────
def _help_text() -> str:
    arena_summary = []
    total_hp = {a: sum(b.hp for b in gd.ARENAS[a]) for a in gd.ARENAS}
    total_atk = {a: sum(b.atk for b in gd.ARENAS[a]) for a in gd.ARENAS}
    total_rew = {a: sum(b.reward for b in gd.ARENAS[a]) for a in gd.ARENAS}
    for a in range(1, gd.max_arena() + 1):
        arena_summary.append(
            f"{a}) {gd.arena_title(a)} | HP {fmt_num(total_hp[a])} | ATK {fmt_num(total_atk[a])} | 🪙 {fmt_num(total_rew[a])}"
        )
    lines = [
        "📘 Помощь",
        SEP,
        "🎯 Шансы AFK-кейсов за тик:",
        "📦 10% | 🔮 5% | 💎 1% | 🔱 0.1% | 🌌 0.05%",
        "",
        "🛡 Бои с боссами:",
    ] + arena_summary + [
        "",
        "💍 Кольца:",
        "• 💍 Кольцо Пепла (+2%) -> +2% 🪙",
        "• 💍 Кольцо Луны (+5%) -> +5% 🪙",
        "• 💍 Кольцо Крови (+10%) -> +10% 🪙",
        "• 💍 Кольцо Пустоты (+20%) -> +20% 🪙",
        "• 💍 Кольцо Владыки (+35%) -> +35% 🪙",
        "",
        "✨ Ауры (Лавка Джинна):",
        "• ✨ Аура Регена — 70 🔯 (+5% HP к регену)",
        "• 🍀 Аура Фортуны — 210 🔯 (x1.5 золото)",
        "• ⚙️ Аура Мастера — 280 🔯 (+30% AFK мощность)",
        "• 🎯 Аура Ловца — 500 🔯 (x2 шансы AFK-кейсов)",
        "• 💀 Аура Гнева — 850 🔯 (+50% урон)",
        "",
        "🗺 Данж: пошаговый, 50 волн, 10 минут.",
        "Режимы: 🪦Гробница (пн/чт), 🕳Грот (вт/пт), 💰Жадность (ср), 🌪Хаос (сб/вс)",
        "",
        "⚔️ Синтез: 3 одинаковых предмета → 1 улучшенный (макс L3)",
        "🔨 Крафт: 10 одинаковых осколков → кольцо",
        "",
        SEP,
        "Команды: профиль, кейсы, инвентарь, трен, боссы, данж, крафт, казино, ивент, помощь",
    ]
    return "\n".join(lines)


# ─────────────────────────────────────────────
#  ТЕКСТ ИВЕНТА
# ─────────────────────────────────────────────
def _event_text(u) -> str:
    mode = _today_dungeon_mode()
    mode_name = DUNGEON_MODE_NAMES.get(mode, mode)
    reward_desc = DUNGEON_REWARD_DESC.get(mode, "")
    day_key = date.today().isoformat()
    tg_id = int(u["tg_id"])
    hour = db.ensure_trader_hour(tg_id, day_key)
    cur_hour = datetime.now().hour
    if JINN_FORCED_UNTIL > int(time.time()):
        jinn_status = "🟢 Открыта (принудительно)"
    elif hour >= 0 and cur_hour == hour:
        jinn_status = "🟢 Открыта"
    elif hour >= 0:
        jinn_status = "🕒 Откроется позже сегодня"
    else:
        jinn_status = "🔴 Закрыта"
    lines = [
        "📅 Ивент дня",
        SEP,
        f"🗺 Данж сегодня: {mode_name}",
        f"🎁 Награды: {reward_desc}",
        f"🛒 Лавка Джинна: {jinn_status}",
        "📣 За 3 минуты до открытия придет уведомление в ЛС",
        SEP,
    ]
    return "\n".join(lines)


# ─────────────────────────────────────────────
#  БОЙ С БОССОМ — VIEW
# ─────────────────────────────────────────────
def _battle_view(bs: BattleState, log_lines: list[str] = None) -> str:
    boss = gd.ARENAS[bs.arena][bs.boss_idx]
    lines = [
        f"⚔️ {boss.name}",
        SEP_BAR,
        f"❤️ Ты: [{fmt_num(bs.player_hp)}/{fmt_num(bs.player_max_hp)}]",
        SEP_BAR,
        f"👾 Босс: [{fmt_num(bs.boss_hp)}/{fmt_num(bs.boss_max_hp)}]",
    ]
    if log_lines:
        lines.append("")
        lines.extend(log_lines)
    return "\n".join(lines)


def _battle_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⚔️ Атаковать", callback_data="battle:attack")],
        [
            InlineKeyboardButton(text="🔄 Обновить", callback_data="battle:refresh"),
            InlineKeyboardButton(text="✖ Закрыть", callback_data="battle:close"),
        ],
    ])


# ─────────────────────────────────────────────
#  ДАНЖ — VIEW
# ─────────────────────────────────────────────
def _dungeon_view(ds: DungeonState) -> str:
    mode_name = DUNGEON_MODE_NAMES.get(ds.mode, ds.mode)
    elapsed = int(time.time() - ds.started_at)
    remaining = max(0, 600 - elapsed)
    shard_str = ""
    if ds.shards:
        parts = [f"{gd.SHARD_NAMES[k]} x{v}" for k, v in sorted(ds.shards.items())]
        shard_str = "\n🧩 " + " | ".join(parts)
    lines = [
        f"{mode_name} | Волна {ds.wave}/{ds.max_waves}",
        f"⏱ Осталось: {remaining}с",
        f"❤️ Ты: [∞/∞]",
    ]
    if ds.enemy_max_hp > 0:
        lines.append(f"👹 Враг: [{fmt_num(ds.enemy_hp)}/{fmt_num(ds.enemy_max_hp)}]")
        lines.append(f"⚔️ ATK врага: {fmt_num(ds.enemy_atk)}")
    lines.append(f"🪙 Накоплено: {fmt_num(ds.gold)} | 🔯 {fmt_num(ds.magic)}{shard_str}")
    if ds.note:
        lines.append(f"\n{ds.note}")
    return "\n".join(lines)


def _dungeon_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⚔️ Атаковать волну", callback_data="dungeon:attack")],
        [
            InlineKeyboardButton(text="🔄 Обновить", callback_data="dungeon:refresh"),
            InlineKeyboardButton(text="🚪 Выйти", callback_data="dungeon:exit"),
        ],
    ])


def _dungeon_finish_text(ds: DungeonState) -> str:
    mode_name = DUNGEON_MODE_NAMES.get(ds.mode, ds.mode)
    shard_lines = []
    for k, v in sorted(ds.shards.items()):
        shard_lines.append(f"  {gd.SHARD_NAMES[k]} x{v}")
    lines = [
        "🏁 ДАНЖ ЗАВЕРШЕН",
        f"🗺 Режим: {mode_name}",
        SEP_BAR,
        "⏱ Лимит забега: 10 минут",
        f"🌊 Пройдено волн: {ds.wave}/50",
        f"🪙 Золото: +{fmt_num(ds.gold)}",
        f"🔯 Маг. монеты: +{fmt_num(ds.magic)}",
        "🧩 Осколки:",
    ]
    if shard_lines:
        lines.extend(shard_lines)
    else:
        lines.append("  Нет")
    return "\n".join(lines)


# ─────────────────────────────────────────────
#  ВЫБОР БОССА — ИНЛАЙН
# ─────────────────────────────────────────────
def _world_select_kb(user_arena: int) -> InlineKeyboardMarkup:
    rows = []
    worlds = [
        (1, "🌲 Мир 1: Лесной предел", 1),
        (2, "🔥 Мир 2: Пылающие глубины", 6),
        (3, "❄️ Мир 3: Ледяное безмолвие", 11),
    ]
    for world_idx, label, min_arena in worlds:
        locked = user_arena < min_arena
        rows.append([
            InlineKeyboardButton(
                text=f"{'🔒 ' if locked else ''}{label}",
                callback_data=f"boss_world:{world_idx}" if not locked else "boss_world_locked",
            )
        ])
    rows.append([InlineKeyboardButton(text="✖ Закрыть", callback_data="boss_close")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _arena_select_kb(user_arena: int, world_idx: int) -> InlineKeyboardMarkup:
    rows = []
    start = (world_idx - 1) * 5 + 1
    end = min(gd.max_arena(), start + 4)
    for a in range(start, end + 1):
        locked = a > user_arena
        label = f"{'🔒 ' if locked else ''}Арена {a}: {gd.arena_title(a)}"
        rows.append([InlineKeyboardButton(
            text=label,
            callback_data=f"boss_arena:{world_idx}:{a}" if not locked else "boss_arena_locked",
        )])
    rows.append([
        InlineKeyboardButton(text="◀ К мирам", callback_data="boss_worlds"),
        InlineKeyboardButton(text="✖ Закрыть", callback_data="boss_close"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _boss_select_kb(arena: int, world_idx: int) -> InlineKeyboardMarkup:
    rows = []
    for i, boss in enumerate(gd.ARENAS[arena]):
        rows.append([InlineKeyboardButton(
            text=f"{boss.name} | HP {fmt_num(boss.hp)} | 🪙{fmt_num(boss.reward)}",
            callback_data=f"boss_pick:{arena}:{i}",
        )])
    rows.append([
        InlineKeyboardButton(text="◀ К аренам", callback_data=f"boss_back:{world_idx}"),
        InlineKeyboardButton(text="✖ Закрыть", callback_data="boss_close"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ─────────────────────────────────────────────
#  МАГАЗИН КЕЙСОВ — ИНЛАЙН
# ─────────────────────────────────────────────
def _shop_arena_kb(user_arena: int) -> InlineKeyboardMarkup:
    rows = []
    for a in range(1, user_arena + 1):
        price = _case_price(a)
        rows.append([
            InlineKeyboardButton(text=f"Арена {a} — {fmt_num(price)} 🪙", callback_data=f"shop_arena:{a}"),
        ])
    rows.append([InlineKeyboardButton(text="✖ Закрыть", callback_data="shop_close")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _shop_buy_kb(arena: int) -> InlineKeyboardMarkup:
    price = _case_price(arena)
    rows = [
        [
            InlineKeyboardButton(text=f"🗡 Оружие x1 ({fmt_num(price)}🪙)", callback_data=f"shop_buy:weapon:{arena}:1"),
            InlineKeyboardButton(text=f"🗡 x3 ({fmt_num(price * 3)}🪙)", callback_data=f"shop_buy:weapon:{arena}:3"),
        ],
        [
            InlineKeyboardButton(text=f"🐾 Питомец x1 ({fmt_num(price)}🪙)", callback_data=f"shop_buy:pet:{arena}:1"),
            InlineKeyboardButton(text=f"🐾 x3 ({fmt_num(price * 3)}🪙)", callback_data=f"shop_buy:pet:{arena}:3"),
        ],
        [InlineKeyboardButton(text="◀ Назад", callback_data="shop_back")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ─────────────────────────────────────────────
#  ЛАВКА ДЖИННА — ИНЛАЙН
# ─────────────────────────────────────────────
def _jinn_kb(u) -> InlineKeyboardMarkup:
    rows = []
    for key, data in gd.AURA_CATALOG.items():
        owned = int(_row_get(u, f"aura_{key}", 0) or 0)
        label = f"{'✅' if owned else '🔮'} {data['name']} — {data['cost']} 🔯"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"jinn_buy:{key}")])
    rows.append([InlineKeyboardButton(text="✖ Закрыть", callback_data="jinn_close")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ─────────────────────────────────────────────
#  ПРОМО — ИНЛАЙН (только создатель)
# ─────────────────────────────────────────────
PROMO_TYPES = [
    ("coins", "🪙 Монеты"),
    ("magic_coins", "🔯 Маг.монеты"),
    ("essence", "💠 Эссенция"),
    ("afk_common", "📦 Об.кейс"),
    ("afk_rare", "🔮 Ред.кейс"),
    ("afk_epic", "💎 Эп.кейс"),
    ("afk_legendary", "🔱 Лег.кейс"),
    ("afk_mythic", "🌌 Миф.кейс"),
    ("weapon_cases_a1", "🗡Кейс-О А1"),
    ("weapon_cases_a2", "🗡Кейс-О А2"),
    ("weapon_cases_a3", "🗡Кейс-О А3"),
    ("weapon_cases_a4", "🗡Кейс-О А4"),
    ("weapon_cases_a5", "🗡Кейс-О А5"),
    ("weapon_cases_a6", "🗡Кейс-О А6"),
    ("weapon_cases_a7", "🗡Кейс-О А7"),
    ("weapon_cases_a8", "🗡Кейс-О А8"),
    ("weapon_cases_a9", "🗡Кейс-О А9"),
    ("weapon_cases_a10", "🗡Кейс-О А10"),
    ("weapon_cases_a11", "🗡Кейс-О А11"),
    ("weapon_cases_a12", "🗡Кейс-О А12"),
    ("weapon_cases_a13", "🗡Кейс-О А13"),
    ("weapon_cases_a14", "🗡Кейс-О А14"),
    ("weapon_cases_a15", "🗡Кейс-О А15"),
    ("pet_cases_a1", "🐾Кейс-П А1"),
    ("pet_cases_a2", "🐾Кейс-П А2"),
    ("pet_cases_a3", "🐾Кейс-П А3"),
    ("pet_cases_a4", "🐾Кейс-П А4"),
    ("pet_cases_a5", "🐾Кейс-П А5"),
    ("pet_cases_a6", "🐾Кейс-П А6"),
    ("pet_cases_a7", "🐾Кейс-П А7"),
    ("pet_cases_a8", "🐾Кейс-П А8"),
    ("pet_cases_a9", "🐾Кейс-П А9"),
    ("pet_cases_a10", "🐾Кейс-П А10"),
    ("pet_cases_a11", "🐾Кейс-П А11"),
    ("pet_cases_a12", "🐾Кейс-П А12"),
    ("pet_cases_a13", "🐾Кейс-П А13"),
    ("pet_cases_a14", "🐾Кейс-П А14"),
    ("pet_cases_a15", "🐾Кейс-П А15"),
    ("percent_coins", "% от баланса монет"),
    ("percent_magic", "% от баланса маг.монет"),
]

PROMO_DURATIONS = [
    (3600, "1 час"),
    (6 * 3600, "6 часов"),
    (12 * 3600, "12 часов"),
    (24 * 3600, "1 день"),
    (3 * 24 * 3600, "3 дня"),
    (7 * 24 * 3600, "7 дней"),
    (30 * 24 * 3600, "30 дней"),
]


def _promo_reward_text(rt: str, amount: int) -> str:
    label = dict(PROMO_TYPES).get(rt, rt)
    if rt.startswith("percent"):
        return f"{label}: {amount}%"
    return f"{label}: +{fmt_num(amount)}"


def _apply_promo_rewards(u, rewards) -> tuple[dict, list[str]]:
    fields = [
        "coins", "magic_coins", "essence",
        "afk_common", "afk_rare", "afk_epic", "afk_legendary", "afk_mythic",
    ]
    for i in range(1, 16):
        fields.append(f"weapon_cases_a{i}")
        fields.append(f"pet_cases_a{i}")

    state = {k: int(_row_get(u, k, 0) or 0) for k in fields}
    lines: list[str] = []

    for rw in rewards:
        rt = str(_row_get(rw, "reward_type", "coins") or "coins")
        rv = int(_row_get(rw, "reward_value", 0) or 0)
        rp = int(_row_get(rw, "reward_percent", 0) or 0)

        if rt == "percent_coins":
            bonus = int(state["coins"] * rp / 100)
            state["coins"] += bonus
            lines.append(f"🪙 +{fmt_num(bonus)} ({rp}% от баланса монет)")
            continue

        if rt == "percent_magic":
            bonus = int(state["magic_coins"] * rp / 100)
            state["magic_coins"] += bonus
            lines.append(f"🔯 +{fmt_num(bonus)} ({rp}% от баланса маг. монет)")
            continue

        if rt in state:
            state[rt] += rv
            lines.append(f"🎁 {_promo_reward_text(rt, rv)}")

    return state, lines


async def _broadcast_promo_and_pin(bot: Bot, promo_id: int, code: str, reward_line: str, uses: int, expires_ts: int):
    users = db.list_users_for_notify()
    text = (
        "📣 Новый промокод!\n"
        f"📋 Код: <code>промо {escape(code)}</code>\n"
        f"🎁 {escape(reward_line)}\n"
        f"👥 Использований: {uses}\n"
        f"⏱ Истекает: {datetime.fromtimestamp(expires_ts).strftime('%d.%m.%Y %H:%M')}"
    )
    for row in users:
        tg_id = int(row["tg_id"])
        if int(row["banned"] or 0):
            continue
        try:
            msg = await bot.send_message(tg_id, text, parse_mode=ParseMode.HTML)
            try:
                await bot.pin_chat_message(tg_id, msg.message_id, disable_notification=True)
                db.add_promo_broadcast(promo_id, tg_id, msg.message_id)
            except Exception:
                pass
        except Exception:
            # Пользователь не стартовал бота/закрыл ЛС и т.д.
            continue


def _promo_type_kb() -> InlineKeyboardMarkup:
    rows = []
    row = []
    for i, (key, label) in enumerate(PROMO_TYPES):
        row.append(InlineKeyboardButton(text=label, callback_data=f"promo_type:{key}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="✖ Отмена", callback_data="promo_cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _promo_amount_kb(type_key: str) -> InlineKeyboardMarkup:
    amounts = [1, 5, 10, 25, 50, 100, 500, 1000, 5000, 10000]
    if type_key.startswith("percent"):
        amounts = [5, 10, 15, 20, 25, 30, 40, 50]
    rows = []
    row = []
    for a in amounts:
        row.append(InlineKeyboardButton(text=str(a), callback_data=f"promo_amount:{a}"))
        if len(row) == 4:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="◀ Назад", callback_data="promo_back_type")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _promo_uses_kb(type_key: str, amount: int) -> InlineKeyboardMarkup:
    uses = [1, 5, 10, 25, 50, 100, 999]
    rows = []
    row = []
    for u in uses:
        row.append(InlineKeyboardButton(text=str(u), callback_data=f"promo_uses:{u}"))
        if len(row) == 4:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="◀ Назад", callback_data="promo_back_amount")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _promo_finalize_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить еще награду", callback_data="promo_more")],
        [InlineKeyboardButton(text="➡️ К использованию", callback_data="promo_next_uses")],
        [InlineKeyboardButton(text="✖ Отмена", callback_data="promo_cancel")],
    ])


def _promo_duration_kb() -> InlineKeyboardMarkup:
    rows = []
    row = []
    for secs, label in PROMO_DURATIONS:
        row.append(InlineKeyboardButton(text=label, callback_data=f"promo_dur:{secs}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="◀ Назад", callback_data="promo_back_uses")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ─────────────────────────────────────────────
#  АДМИН ПАНЕЛЬ
# ─────────────────────────────────────────────
ADM_ACTIONS = [
    ("coins", "Монеты"),
    ("essence", "Эссенция"),
    ("cases", "Кейсы"),
    ("rank_idx", "Ранг"),
    ("vip_lvl", "VIP"),
    ("rebirth_count", "Ребёрты"),
    ("arena", "Арена"),
    ("hp_boost", "HP (итог)"),
    ("admin_role", "Админ роль"),
    ("ring_level", "Кольцо"),
    ("aura", "Аура"),
    ("jinn_on", "🧞 Джинн ВКЛ 1ч"),
    ("jinn_off", "🌑 Джинн ВЫКЛ"),
    ("profile_note", "Текст профиля"),
    ("ban", "Бан"),
    ("unban", "Разбан"),
    ("mute", "Мут"),
    ("unmute", "Размут"),
    ("reset", "🔄 Полный сброс"),
]


def _admin_kb() -> InlineKeyboardMarkup:
    rows = []
    row = []
    for key, label in ADM_ACTIONS:
        row.append(InlineKeyboardButton(text=label, callback_data=f"adm_act:{key}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([
        InlineKeyboardButton(text="✅ Подтвердить", callback_data="adm_confirm"),
        InlineKeyboardButton(text="🔄 Сброс", callback_data="adm_reset"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _admin_view_text(ctx: dict) -> str:
    action = ctx.get("action", "-")
    value = ctx.get("value", "-")
    target = ctx.get("target_id", "-")
    hint = {
        "coins": "Введи сумму монет (можно отрицательную)",
        "essence": "Введи кол-во эссенции",
        "cases": "Введи: коN=кол-во / кпN=кол-во / об=кол-во / ред=кол-во / эп=кол-во / лег=кол-во / мифч=кол-во",
        "rank_idx": "Введи индекс ранга 0-8",
        "vip_lvl": "Введи VIP уровень 0-5",
        "rebirth_count": "Введи кол-во ребёртов",
        "arena": "Введи арену 1-15",
        "hp_boost": "Введи значение HP boost",
        "admin_role": "Введи роль 0-5",
        "ring_level": "Введи уровень кольца 0-5",
        "aura": "Введи: regen/fortune/master/hunter/wrath/clear",
        "profile_note": "Введи текст заметки профиля",
        "ban": "Введи причину (или '-'). Затем подтверди.",
        "unban": "Подтверди разбан.",
        "mute": "Введи время: 10m / 2h / 1d",
        "unmute": "Подтверди размут.",
        "jinn_on": "Нажми Подтвердить — Джинн откроется на 1 час.",
        "jinn_off": "Нажми Подтвердить — Джинн закроется.",
        "reset": "⚠️ ПОЛНЫЙ СБРОС. Нажми Подтвердить для сброса.",
    }.get(action, "Выбери действие и цель.")
    action_label = dict(ADM_ACTIONS).get(action, action)
    return (
        f"⚙️ Админ панель\n"
        f"Действие: {action_label if action != '-' else '-'}\n"
        f"Ввод: {value}\n"
        f"Цель ID: {target}\n\n"
        f"💡 {hint}"
    )


# ─────────────────────────────────────────────
#  РОУТЕР И МИДЛВАРЬ
# ─────────────────────────────────────────────
router = Router()


async def _check_access(message: Message) -> tuple[bool, object]:
    """Проверяет доступ (DEV_MODE + бан + мут). Возвращает (ok, user)."""
    tg_id = message.from_user.id
    username = message.from_user.username or str(tg_id)
    db.create_user(tg_id, username)
    u = db.get_user(tg_id)
    if u is None:
        return False, None

    is_su = tg_id in SUPER_ADMINS

    # Бот открыт для всех пользователей.

    if int(u["banned"] or 0) and not is_su:
        await message.answer("🚫 Ты забанен в боте.")
        return False, u

    muted = int(u["muted_until"] or 0)
    if muted > time.time() and not is_su:
        mins = int((muted - time.time()) / 60)
        if message.chat.type == ChatType.PRIVATE:
            await message.answer(f"🔇 Ты замучен ещё на {mins} мин.")
        return False, u

    return True, u


async def _check_cb_access(cb: CallbackQuery) -> tuple[bool, object]:
    tg_id = cb.from_user.id
    username = cb.from_user.username or str(tg_id)
    db.create_user(tg_id, username)
    u = db.get_user(tg_id)
    if u is None:
        await cb.answer("Профиль не найден.", show_alert=True)
        return False, None
    if int(u["banned"] or 0) and tg_id not in SUPER_ADMINS:
        await cb.answer("🚫 Ты забанен.", show_alert=True)
        return False, u
    return True, u


# ─────────────────────────────────────────────
#  /start
# ─────────────────────────────────────────────
@router.message(CommandStart())
async def cmd_start(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    nick = _display_name(u)
    if message.chat.type == ChatType.PRIVATE:
        await message.answer(
            f"⚔️ Добро пожаловать в Risen Solo, {nick}!\n\nИспользуй кнопки ниже или команды.",
            reply_markup=main_kb(),
        )
    else:
        # группа — убираем клавиатуру один раз
        if message.chat.id not in GROUP_CLEANED:
            GROUP_CLEANED.add(message.chat.id)
            await message.answer("⚔️ Risen Solo активен в этом чате.", reply_markup=remove_kb())
        else:
            await message.answer("⚔️ Risen Solo активен.")


@router.message(F.text.lower() == "меню")
async def cmd_menu(message: Message):
    ok, _ = await _check_access(message)
    if not ok:
        return
    await _switch_keyboard(message, menu_kb())


@router.message(F.text.lower() == "назад")
async def cmd_back_to_main(message: Message):
    ok, _ = await _check_access(message)
    if not ok:
        return
    await _switch_keyboard(message, main_kb())


@router.message(Command("worlds"))
@router.message(F.text.lower() == "миры")
async def cmd_worlds(message: Message):
    ok, _ = await _check_access(message)
    if not ok:
        return
    lines = [
        "🌍 Миры",
        SEP_BAR,
        "1) Лесной предел: арены 1-5",
        "2) Пылающие глубины: арены 6-10",
        "3) Ледяное безмолвие: арены 11-15",
        SEP_BAR,
        "Команда: боссы",
    ]
    await message.answer("\n".join(lines))


# ─────────────────────────────────────────────
#  ПРОФИЛЬ
# ─────────────────────────────────────────────
@router.message(Command("profile"))
@router.message(F.text.lower().in_({"проф", "профиль"}))
async def cmd_profile(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    text = _profile_text(u)
    await message.answer(text)


# /prof [id|reply]
@router.message(Command("prof"))
async def cmd_prof_admin(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    if not _is_creator(u):
        return
    target_id = None
    if message.reply_to_message:
        target_id = message.reply_to_message.from_user.id
    else:
        parts = message.text.split()
        if len(parts) >= 2:
            try:
                target_id = int(parts[1])
            except Exception:
                pass
    if not target_id:
        await message.answer("Использование: /prof [id] или ответ на сообщение.")
        return
    tu = db.get_user(target_id)
    if not tu:
        await message.answer("Игрок не найден.")
        return
    text = _profile_text(tu, is_admin_view=True)
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="⚙️ Админ действия", callback_data=f"prof_adm:{target_id}"),
    ]])
    await message.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("prof_adm:"))
async def cb_prof_adm(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    if not _is_creator(u):
        await cb.answer("Нет доступа.", show_alert=True)
        return
    target_id = int(cb.data.split(":")[1])
    ADMIN_CTX[cb.from_user.id] = {"action": "-", "value": "-", "target_id": target_id}
    await _safe_edit_cb(cb, _admin_view_text(ADMIN_CTX[cb.from_user.id]), reply_markup=_admin_kb())
    await cb.answer()


# ─────────────────────────────────────────────
#  СМЕНА НИКА
# ─────────────────────────────────────────────
@router.message(Command("nick"))
@router.message(F.text.lower().in_({"сменить ник", "ник сменить"}))
async def cmd_nick_prompt(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    NICK_PENDING.add(message.from_user.id)
    await message.answer("✏️ Введи новый ник (3–16 символов):")


@router.message(lambda m: bool(m.text) and m.from_user is not None and m.from_user.id in NICK_PENDING)
async def handle_nick_input(message: Message):
    tg_id = message.from_user.id
    if tg_id not in NICK_PENDING:
        return  # не ждём ника — передаём дальше
    NICK_PENDING.discard(tg_id)
    nick = message.text.strip()
    if len(nick) < 3 or len(nick) > 16:
        await message.answer("❌ Ник должен быть от 3 до 16 символов.")
        return
    db.update_user(tg_id, nickname=nick)
    await message.answer(f"✅ Ник изменён на: {nick}")


# ─────────────────────────────────────────────
#  ТРЕНИРОВКА
# ─────────────────────────────────────────────
@router.message(Command("train"))
@router.message(F.text.lower().in_({"трен", "тренировка"}))
async def cmd_train(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    now = int(time.time())
    tg_id = int(u["tg_id"])

    if int(u["training_active"] or 0):
        # Тренировка активна — завершаем досрочно
        started = int(u["last_train_time"] or now)
        elapsed = min(now - started, _train_duration_secs(u))
        ticks = elapsed // 6
        pet_mult = 1 + (_player_pet_bonus(u) // 20)
        power_gain = int(ticks * pet_mult * _aura_power_mult(u) * 0.8)
        hunter = _aura_hunter(u)
        cases_got = {"common": 0, "rare": 0, "epic": 0, "legendary": 0, "mythic": 0}
        chance_map = {
            "common": 0.04,
            "rare": 0.018,
            "epic": 0.003,
            "legendary": 0.0003,
            "mythic": 0.0001,
        }
        if int(u["vip_lvl"] or 0) >= 4:
            chance_map["mythic"] = max(chance_map["mythic"], 0.001)
        if hunter:
            chance_map = {k: v * 2 for k, v in chance_map.items()}
        for _ in range(ticks):
            for key, chance in chance_map.items():
                if random.random() < chance:
                    cases_got[key] += 1
        db.update_user(tg_id,
                       power=int(u["power"] or 0) + power_gain,
                       training_active=0,
                       training_until=0,
                       )
        for key, cnt in cases_got.items():
            if cnt > 0:
                db.add_case_count(tg_id, key, cnt)
        mins = elapsed // 60
        secs = elapsed % 60
        case_lines = [f"  {gd.AFK_CASES[k]}: +{v}" for k, v in cases_got.items() if v > 0]
        text = (
            f"⚙️ Тренировка завершена\n"
            f"⏱ Время: {mins}м {secs}с\n"
            f"⚙️ Получено мощности: +{fmt_num(power_gain)}\n"
        )
        if case_lines:
            text += "📦 Кейсы:\n" + "\n".join(case_lines)
        await message.answer(text)
        return

    # Запуск тренировки
    db.update_user(tg_id,
                   training_active=1,
                   last_train_time=now,
                   training_until=now + _train_duration_secs(u),
                   )
    dur_h = _train_duration_secs(u) // 3600
    await message.answer(
        "🏋️ Тренировка начата!\n"
        f"Длительность: до {dur_h} ч.\n"
        "Чтобы завершить досрочно — снова напиши «трен»."
    )


# ─────────────────────────────────────────────
#  КЕЙСЫ — ПОКАЗ
# ─────────────────────────────────────────────
@router.message(Command("cases"))
@router.message(F.text.lower().in_({"к", "кейсы"}))
async def cmd_cases(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    text = _cases_text(u)
    # Кнопка магазина только в ЛС
    kb = None
    if message.chat.type == ChatType.PRIVATE:
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="🛒 Купить кейсы", callback_data="shop_open"),
        ]])
    await message.answer(text, reply_markup=kb)


# ─────────────────────────────────────────────
#  МАГАЗИН КЕЙСОВ — КОЛЛБЭКИ
# ─────────────────────────────────────────────
@router.callback_query(F.data == "shop_open")
async def cb_shop_open(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    arena = int(u["arena"] or 1)
    await _safe_edit_cb(cb, "🛒 Магазин кейсов\nВыбери арену:", reply_markup=_shop_arena_kb(arena))
    await cb.answer()


@router.callback_query(F.data == "shop_back")
async def cb_shop_back(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    arena = int(u["arena"] or 1)
    await _safe_edit_cb(cb, "🛒 Магазин кейсов\nВыбери арену:", reply_markup=_shop_arena_kb(arena))
    await cb.answer()


@router.callback_query(F.data == "shop_close")
async def cb_shop_close(cb: CallbackQuery):
    await _safe_edit_cb(cb, "🛒 Магазин закрыт.")
    await cb.answer()


@router.callback_query(F.data.startswith("shop_arena:"))
async def cb_shop_arena(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    arena = int(cb.data.split(":")[1])
    user_arena = int(u["arena"] or 1)
    if arena > user_arena:
        await cb.answer("🔒 Эта арена ещё не открыта.", show_alert=True)
        return
    price = _case_price(arena)
    text = (
        f"🛒 Арена {arena}: {gd.arena_title(arena)}\n"
        f"Цена: {fmt_num(price)} 🪙 за кейс\n"
        f"Твои монеты: {fmt_num(int(u['coins'] or 0))} 🪙"
    )
    await _safe_edit_cb(cb, text, reply_markup=_shop_buy_kb(arena))
    await cb.answer()


@router.callback_query(F.data.startswith("shop_buy:"))
async def cb_shop_buy(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    _, item_type, arena_s, qty_s = cb.data.split(":")
    arena = int(arena_s)
    qty = int(qty_s)
    user_arena = int(u["arena"] or 1)
    if arena > user_arena:
        await cb.answer("🔒 Арена не открыта.", show_alert=True)
        return
    price = _case_price(arena) * qty
    coins = int(u["coins"] or 0)
    if coins < price:
        await cb.answer(f"💸 Недостаточно монет. Нужно: {fmt_num(price)}", show_alert=True)
        return
    tg_id = int(u["tg_id"])
    db.update_user(tg_id, coins=coins - price)
    col = f"weapon_cases_a{arena}" if item_type == "weapon" else f"pet_cases_a{arena}"
    cur = int(u[col] or 0)
    db.update_user(tg_id, **{col: cur + qty})
    icon = "🗡" if item_type == "weapon" else "🐾"
    await cb.answer(f"✅ Куплено {qty} {icon} кейс(ов) арены {arena}!", show_alert=True)
    # Обновляем экран
    u2 = db.get_user(tg_id)
    await _safe_edit_cb(
        cb,
        f"🛒 Арена {arena}: {gd.arena_title(arena)}\nЦена: {fmt_num(_case_price(arena))} 🪙 за кейс\nТвои монеты: {fmt_num(int(u2['coins'] or 0))} 🪙",
        reply_markup=_shop_buy_kb(arena),
    )


# ─────────────────────────────────────────────
#  ОТКРЫТИЕ КЕЙСОВ
# ─────────────────────────────────────────────
def _open_afk_cases(u, case_key: str, count: int) -> str:
    tg_id = int(u["tg_id"])
    if not db.consume_case_count(tg_id, case_key, count):
        return f"❌ Недостаточно кейсов ({gd.AFK_CASES.get(case_key, case_key)})."
    rank_idx = int(u["rank_idx"] or 0)
    ring_mult = _ring_bonus_mult(u)
    aura_mult = _aura_gold_mult(u)
    total_coins = 0
    for _ in range(count):
        coins = gd.afk_case_coins(case_key, rank_idx)
        total_coins += int(coins * ring_mult * aura_mult)
    db.update_user(tg_id, coins=int(u["coins"] or 0) + total_coins)
    icon = {"common": "📦", "rare": "🔮", "epic": "💎", "legendary": "🔱", "mythic": "🌌"}.get(case_key,
                                                                                                             "📦")
    return (
            f"{icon} Открыто {count} кейс(ов): {gd.AFK_CASES.get(case_key, case_key)}\n"
            f"🪙 Получено: +{fmt_num(total_coins)}"
    )


def _open_item_cases(u, item_type: str, arena: int, count: int) -> str:
    tg_id = int(u["tg_id"])
    user_arena = int(u["arena"] or 1)
    if arena > user_arena:
        return "❌ Эта арена ещё не открыта."
    col = f"weapon_cases_a{arena}" if item_type == "weapon" else f"pet_cases_a{arena}"
    cur = int(u[col] or 0)
    if cur < count:
        return f"❌ Недостаточно кейсов (есть {cur}, нужно {count})."
    db.update_user(tg_id, **{col: cur - count})
    items_got = []
    for _ in range(count):
        bonus = gd.get_weapon_roll(arena) if item_type == "weapon" else gd.get_pet_roll(arena)
        name = gd.get_weapon_name(bonus) if item_type == "weapon" else gd.get_pet_name(bonus, arena)
        db.add_inventory_item(tg_id, item_type, name, 1, bonus, 1)
        icon = "🗡" if item_type == "weapon" else "🐾"
        items_got.append(f"  {icon} {name} +{bonus}")
    header = f"{'🗡 Оружие' if item_type == 'weapon' else '🐾 Питомец'} — Арена {arena} — {count} кейс(ов):\n"
    return header + "\n".join(items_got)


@router.message(F.text.lower().regexp(r'^отк\s+'))
async def cmd_open_case(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    text = message.text.strip().lower()
    parts = text.split()
    if parts[0] != "отк" or len(parts) < 2:
        return
    sub = parts[1]
    count = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else 1
    count = max(1, min(count, _max_case_open_count(u)))

    afk_map = {
        "об": "common", "ред": "rare", "эп": "epic", "лег": "legendary", "мифч": "mythic",
    }
    if sub in afk_map:
        result = _open_afk_cases(u, afk_map[sub], count)
        await message.answer(result)
        return

    # отк коN / отк кпN
    import re
    m = re.match(r'^ко([1-9]|1[0-5])$', sub)
    if m:
        arena = int(m.group(1))
        result = _open_item_cases(u, "weapon", arena, count)
        await message.answer(result)
        return
    m = re.match(r'^кп([1-9]|1[0-5])$', sub)
    if m:
        arena = int(m.group(1))
        result = _open_item_cases(u, "pet", arena, count)
        await message.answer(result)
        return


# ─────────────────────────────────────────────
#  ИНВЕНТАРЬ
# ─────────────────────────────────────────────
@router.message(Command("inventory"))
@router.message(F.text.lower().in_({"инв", "инвентарь"}))
async def cmd_inventory(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    text = _inventory_text(u)
    if len(text) > 3500:
        bio = BytesIO(text.encode("utf-8"))
        bio.name = f"inventory_{u['tg_id']}.txt"
        await message.answer_document(
            BufferedInputFile(bio.read(), filename=bio.name),
            caption="Инвентарь большой, отправляю файлом."
        )
    else:
        await message.answer(
            f"\n{text}\n",
            parse_mode=ParseMode.HTML,
        )


# ─────────────────────────────────────────────
#  БАНК
# ─────────────────────────────────────────────
@router.message(F.text.lower() == "банк")
async def cmd_bank(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    tg_id = int(u["tg_id"])
    items = db.inventory_banked_list(tg_id)
    if not items:
        await message.answer("🏦 Банк пуст.\nКоманды: банк положить [id] | банк снять [id]")
        return
    lines = ["🏦 Банк предметов:"]
    for it in items:
        icon = "🗡" if it["type"] == "weapon" else "🐾"
        lines.append(f"{icon} ID {it['id']} | {it['name']} | L{it['level']} | +{it['bonus']} | x{it['count']}")
    lines.append("\nУправление: банк положить [id] | банк снять [id]")
    text = "\n".join(lines)
    if len(text) > 3500:
        bio = BytesIO(text.encode("utf-8"))
        await message.answer_document(
            BufferedInputFile(bio.read(), filename=f"bank_{tg_id}.txt"),
            caption="Инвентарь большой, отправляю файлом."
        )
    else:
        await message.answer(
            f"\n{text}\n",
            parse_mode=ParseMode.HTML,
        )


@router.message(F.text.lower().regexp(r'^банк\s+(положить|снять)\s+\d+$'))
async def cmd_bank_action(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    parts = message.text.strip().lower().split()
    action = parts[1]
    item_id = int(parts[2])
    tg_id = int(u["tg_id"])
    to_bank = action == "положить"
    ok2 = db.set_inventory_bank(tg_id, item_id, to_bank)
    if ok2:
        await message.answer(f"✅ Предмет {item_id} {'перемещён в банк' if to_bank else 'извлечён из банка'}.")
    else:
        await message.answer("❌ Предмет не найден.")


# ─────────────────────────────────────────────
#  ПРОДАЖА
# ─────────────────────────────────────────────
@router.message(F.text.lower().regexp(r'^прод\s+\d+(\s+\d+)?$'))
async def cmd_sell(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    parts = message.text.strip().split()
    item_id = int(parts[1])
    qty = int(parts[2]) if len(parts) >= 3 else 1
    tg_id = int(u["tg_id"])
    it = db.get_inventory_item(tg_id, item_id)
    if not it:
        await message.answer("❌ Предмет не найден.")
        return
    if int(it["in_bank"]):
        await message.answer("❌ Предмет в банке — снача извлеки.")
        return
    eq_w = int(u["equipped_weapon_id"] or 0)
    eq_p = int(u["equipped_pet_id"] or 0)
    if it["id"] in (eq_w, eq_p):
        await message.answer("❌ Нельзя продать надетый предмет.")
        return
    qty = min(qty, int(it["count"]))
    gain = _sell_price(int(it["bonus"]), int(it["level"]), qty)
    db.consume_inventory_item(tg_id, item_id, qty)
    db.update_user(tg_id, coins=int(u["coins"] or 0) + gain)
    await message.answer(f"✅ Продано x{qty} «{it['name']}» за {fmt_num(gain)} 🪙")


@router.message(F.text.lower().in_({"сел о", "сел п"}))
async def cmd_sell_all(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    tg_id = int(u["tg_id"])
    item_type = "weapon" if "о" in message.text.lower() else "pet"
    eq_w = int(u["equipped_weapon_id"] or 0)
    eq_p = int(u["equipped_pet_id"] or 0)
    items = db.inventory_list(tg_id, limit=500)
    total_gain = 0
    total_count = 0
    for it in items:
        if it["type"] != item_type:
            continue
        if it["in_bank"]:
            continue
        if it["id"] in (eq_w, eq_p):
            continue
        gain = _sell_price(int(it["bonus"]), int(it["level"]), int(it["count"]))
        total_gain += gain
        total_count += int(it["count"])
        db.consume_inventory_item(tg_id, it["id"], int(it["count"]))
    db.update_user(tg_id, coins=int(u["coins"] or 0) + total_gain)
    icon = "🗡" if item_type == "weapon" else "🐾"
    await message.answer(f"✅ Продано {total_count} {icon} предметов за {fmt_num(total_gain)} 🪙")


# ─────────────────────────────────────────────
#  СИНТЕЗ
# ─────────────────────────────────────────────
@router.message(Command("upgrade"))
@router.message(F.text.lower().regexp(r'^(син|синтез)(\s+\d+)?(\s+\d+)?$'))
async def cmd_synth(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    parts = message.text.strip().split()
    # "синтез" или "син" без аргументов — авто
    if len(parts) == 1 or (len(parts) == 2 and not parts[1].isdigit()):
        result = db.upgrade_three_to_one(int(u["tg_id"]))
        if not result:
            await message.answer("❌ Нет 3 одинаковых предметов для синтеза (L1 или L2).")
        else:
            await message.answer(
                f"🔄 Синтез успешен!\n"
                f"📦 {result['name']} L{result['new_level']} +{result['new_bonus']}"
            )
        return
    # "син [id] [кол]"
    try:
        item_id = int(parts[1]) if len(parts) >= 2 else 0
        qty = int(parts[2]) if len(parts) >= 3 else 3
    except Exception:
        await message.answer("❌ Использование: син [id] [кол-во]")
        return
    result = db.synth_by_item_id(int(u["tg_id"]), item_id, qty)
    if not result:
        await message.answer("❌ Синтез невозможен (нет предмета, в банке, или L3).")
    else:
        await message.answer(
            f"🔄 Синтез: использовано {result['used_count']} шт.\n"
            f"✨ Создано {result['created_count']} шт.: {result['name']} L{result['new_level']} +{result['new_bonus']}\n"
            f"📦 Осталось: {result['left_count']} шт."
        )


# ─────────────────────────────────────────────
#  КРАФТ КОЛЕЦ
# ─────────────────────────────────────────────
@router.message(Command("craft"))
@router.message(F.text.lower().in_({"крафт"}))
async def cmd_craft(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    tg_id = int(u["tg_id"])
    # Ищем осколок с 10+ штуками
    for i in range(1, 6):
        cnt = int(u[f"shard_{i}"] or 0)
        if cnt >= 10:
            new_ring = i
            new_cnt = cnt - 10
            cur_ring = int(u["ring_level"] or 0)
            updated_ring = max(cur_ring, new_ring)
            updates = {f"shard_{i}": new_cnt, "ring_level": updated_ring}
            if int(u["active_ring_level"] or 0) == 0:
                updates["active_ring_level"] = new_ring
            db.update_user(tg_id, **updates)
            ring_name = gd.RING_NAMES.get(new_ring, "")
            await message.answer(
                f"🔨 Крафт успешен!\n"
                f"💍 Создано: {ring_name}\n"
                f"🧩 Осколков {gd.SHARD_NAMES[i]} осталось: {new_cnt}"
            )
            return
    await message.answer("❌ Нужно 10 одинаковых осколков для крафта кольца.")


# ─────────────────────────────────────────────
#  ЭКИПИРОВКА
# ─────────────────────────────────────────────
@router.message(Command("loadout"))
@router.message(F.text.lower().in_({"экип", "экипировка"}))
async def cmd_loadout(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    if message.chat.type != ChatType.PRIVATE:
        await message.answer(_loadout_text(u))
        return
    await message.answer(_loadout_text(u), reply_markup=_loadout_kb(u))


@router.message(F.text.lower().regexp(r'^одеть\s+(оружие|пета)\s+\d+(\s+\d+)?$'))
async def cmd_equip_item(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    parts = message.text.strip().lower().split()
    item_type = "weapon" if parts[1] == "оружие" else "pet"
    item_id = int(parts[2])
    target_id = int(parts[3]) if len(parts) >= 4 else int(u["tg_id"])
    if target_id != int(u["tg_id"]) and not _is_creator(u):
        await message.answer("❌ Нет прав надевать предметы другим.")
        return
    if db.set_equipped_item(target_id, item_type, item_id):
        await message.answer(f"✅ Предмет {item_id} надет.")
    else:
        await message.answer("❌ Предмет не найден или в банке.")


@router.callback_query(F.data.startswith("ring:"))
async def cb_ring(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    lvl = int(cb.data.split(":")[1])
    ring_level = int(u["ring_level"] or 0)
    if lvl > ring_level:
        await cb.answer("❌ Это кольцо ещё не доступно.", show_alert=True)
        return
    db.update_user(int(u["tg_id"]), active_ring_level=lvl)
    u2 = db.get_user(int(u["tg_id"]))
    await _safe_edit_cb(cb, _loadout_text(u2), reply_markup=_loadout_kb(u2))
    await cb.answer(f"💍 Кольцо выбрано: {gd.RING_NAMES.get(lvl, 'Нет')}")


@router.callback_query(F.data.startswith("aura:"))
async def cb_aura(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    aura_key = cb.data.split(":")[1]
    tg_id = int(u["tg_id"])
    if aura_key and not int(_row_get(u, f"aura_{aura_key}", 0) or 0):
        await cb.answer("❌ Эта аура не куплена.", show_alert=True)
        return
    db.update_user(tg_id, active_aura=aura_key)
    u2 = db.get_user(tg_id)
    await _safe_edit_cb(cb, _loadout_text(u2), reply_markup=_loadout_kb(u2))
    name = gd.AURA_CATALOG[aura_key]["name"] if aura_key in gd.AURA_CATALOG else "Нет"
    await cb.answer(f"✨ Аура: {name}")


@router.callback_query(F.data == "loadout:best")
async def cb_loadout_best(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    tg_id = int(u["tg_id"])
    # Лучшее оружие и питомец вне банка
    import sqlite3 as _sq
    con = _sq.connect("bot.db", timeout=30)
    con.row_factory = _sq.Row
    w = con.execute(
        "SELECT id FROM inventory WHERE tg_id=? AND type='weapon' AND in_bank=0 ORDER BY bonus DESC LIMIT 1",
        (tg_id,)
    ).fetchone()
    p = con.execute(
        "SELECT id FROM inventory WHERE tg_id=? AND type='pet' AND in_bank=0 ORDER BY bonus DESC LIMIT 1",
        (tg_id,)
    ).fetchone()
    con.close()
    updates = {}
    if w:
        updates["equipped_weapon_id"] = int(w["id"])
    if p:
        updates["equipped_pet_id"] = int(p["id"])
    if updates:
        db.update_user(tg_id, **updates)
    u2 = db.get_user(tg_id)
    await _safe_edit_cb(cb, _loadout_text(u2), reply_markup=_loadout_kb(u2))
    await cb.answer("⚡ Лучшее одето!")


@router.callback_query(F.data == "loadout:refresh")
async def cb_loadout_refresh(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    u2 = db.get_user(int(u["tg_id"]))
    await _safe_edit_cb(cb, _loadout_text(u2), reply_markup=_loadout_kb(u2))
    await cb.answer()


@router.callback_query(F.data == "loadout:close")
async def cb_loadout_close(cb: CallbackQuery):
    await _safe_edit_cb(cb, "🧩 Экипировка закрыта.")
    await cb.answer()


# ─────────────────────────────────────────────
#  БОССЫ
# ─────────────────────────────────────────────
@router.message(F.text.lower().in_({"боссы", "boss"}))
async def cmd_bosses(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    if message.chat.type != ChatType.PRIVATE:
        await message.answer("⚔️ Боссы доступны только в ЛС.")
        return
    user_arena = int(u["arena"] or 1)
    await message.answer("⚔️ Выбери мир для боя:", reply_markup=_world_select_kb(user_arena))


@router.callback_query(F.data == "boss_worlds")
async def cb_boss_worlds(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    user_arena = int(u["arena"] or 1)
    await _safe_edit_cb(cb, "⚔️ Выбери мир для боя:", reply_markup=_world_select_kb(user_arena))
    await cb.answer()


@router.callback_query(F.data.startswith("boss_world:"))
async def cb_boss_world(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    world_idx = int(cb.data.split(":")[1])
    user_arena = int(u["arena"] or 1)
    start = (world_idx - 1) * 5 + 1
    if user_arena < start:
        await cb.answer("🔒 Этот мир еще не открыт.", show_alert=True)
        return
    await _safe_edit_cb(cb, f"⚔️ Мир {world_idx}. Выбери арену:", reply_markup=_arena_select_kb(user_arena, world_idx))
    await cb.answer()


@router.callback_query(F.data.startswith("boss_arena:"))
async def cb_boss_arena(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    _, world_s, arena_s = cb.data.split(":")
    world_idx = int(world_s)
    arena = int(arena_s)
    user_arena = int(u["arena"] or 1)
    if arena > user_arena:
        await cb.answer("🔒 Арена не открыта.", show_alert=True)
        return
    await _safe_edit_cb(cb,
                        f"⚔️ Арена {arena}: {gd.arena_title(arena)}\n🌫 {gd.arena_mood(arena)}\nВыбери босса:",
                        reply_markup=_boss_select_kb(arena, world_idx),
                        )
    await cb.answer()


@router.callback_query(F.data.startswith("boss_back:"))
async def cb_boss_back(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    world_idx = int(cb.data.split(":")[1])
    user_arena = int(u["arena"] or 1)
    await _safe_edit_cb(cb, f"⚔️ Мир {world_idx}. Выбери арену:", reply_markup=_arena_select_kb(user_arena, world_idx))
    await cb.answer()


@router.callback_query(F.data == "boss_world_locked")
async def cb_boss_world_locked(cb: CallbackQuery):
    await cb.answer("🔒 Этот мир ещё не открыт.", show_alert=True)


@router.callback_query(F.data == "boss_arena_locked")
async def cb_boss_arena_locked(cb: CallbackQuery):
    await cb.answer("🔒 Эта арена ещё не открыта.", show_alert=True)


@router.callback_query(F.data == "boss_close")
async def cb_boss_close(cb: CallbackQuery):
    await _safe_edit_cb(cb, "⚔️ Боссы закрыты.")
    await cb.answer()


@router.callback_query(F.data.startswith("boss_pick:"))
async def cb_boss_pick(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    tg_id = int(u["tg_id"])
    _, arena_s, idx_s = cb.data.split(":")
    arena = int(arena_s)
    boss_idx = int(idx_s)
    if tg_id in ACTIVE_BATTLES:
        await cb.answer("⚔️ Уже идёт бой!", show_alert=True)
        return
    boss = gd.ARENAS[arena][boss_idx]
    player_max_hp = _calc_player_max_hp(u)
    bs = BattleState(
        user_id=tg_id,
        arena=arena,
        boss_idx=boss_idx,
        boss_hp=boss.hp,
        boss_max_hp=boss.hp,
        player_hp=player_max_hp,
        player_max_hp=player_max_hp,
        msg_id=cb.message.message_id,
        chat_id=cb.message.chat.id,
    )
    ACTIVE_BATTLES[tg_id] = bs
    ACTIVE_BATTLES_BY_MSG[(cb.message.chat.id, cb.message.message_id)] = tg_id
    await _safe_edit_cb(cb, _battle_view(bs), reply_markup=_battle_kb())
    await cb.answer()


@router.callback_query(F.data.startswith("battle:"))
async def cb_battle(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    tg_id = int(u["tg_id"])
    action = cb.data.split(":")[1]

    bs = ACTIVE_BATTLES.get(tg_id)
    if not bs:
        await cb.answer("Бой не найден.", show_alert=True)
        return

    if action == "close":
        ACTIVE_BATTLES.pop(tg_id, None)
        ACTIVE_BATTLES_BY_MSG.pop((bs.chat_id, bs.msg_id), None)
        await _safe_edit_cb(cb, "⚔️ Бой прерван.")
        await cb.answer()
        return

    if action == "refresh":
        # Применяем реген
        now = time.time()
        elapsed = now - bs.last_regen
        if elapsed >= 4:
            ticks = int(elapsed // 4)
            regen = _calc_regen(u) * ticks
            bs.player_hp = min(bs.player_max_hp, bs.player_hp + regen)
            bs.last_regen = now
        await _safe_edit_cb(cb, _battle_view(bs), reply_markup=_battle_kb())
        await cb.answer()
        return

    if action == "attack":
        log_lines = []
        regen_heal = 0
        # Реген
        now = time.time()
        elapsed = now - bs.last_regen
        if elapsed >= 4:
            ticks = int(elapsed // 4)
            heal = _calc_regen(u) * ticks
            prev_hp = bs.player_hp
            bs.player_hp = min(bs.player_max_hp, bs.player_hp + heal)
            regen_heal = max(0, bs.player_hp - prev_hp)
            bs.last_regen = now

        # Урон игрока
        player_dmg = _calc_player_damage(u)
        crit = random.random() < 0.01
        if crit:
            player_dmg = int(player_dmg * 1.5)
        bs.boss_hp -= player_dmg
        log_lines.append(f"⚔️ Ты нанес: {fmt_num(player_dmg)} урона{' (крит!)' if crit else ''}")

        if bs.boss_hp <= 0:
            bs.boss_hp = 0
            # Победа
            boss = gd.ARENAS[bs.arena][bs.boss_idx]
            ring_mult = _ring_bonus_mult(u)
            aura_mult = _aura_gold_mult(u)
            vip_mult = _vip_gold_mult(u)
            wd = date.today().weekday()
            day_mult = 2 if wd == 2 else 1  # среда x2
            reward = int(boss.reward * ring_mult * aura_mult * vip_mult * day_mult * 0.85)
            next_progress = min(3, int(u["boss_progress"] or 0) + 1)
            db.update_user(tg_id,
                           coins=int(u["coins"] or 0) + reward,
                           total_boss_kills=int(u["total_boss_kills"] or 0) + 1,
                           boss_progress=next_progress,
                           )
            ACTIVE_BATTLES.pop(tg_id, None)
            ACTIVE_BATTLES_BY_MSG.pop((bs.chat_id, bs.msg_id), None)
            txt = (
                    f"🏆 Победа над {boss.name}!\n"
                    f"🪙 Награда: +{fmt_num(reward)}\n"
                    f"🏟 Прогресс арены: {next_progress}/3"
                    + (" (x2 среда!)" if wd == 2 else "")
            )
            await _safe_edit_cb(cb, txt)
            await cb.answer("🏆 Победа!")
            return

        # Урон босса
        boss = gd.ARENAS[bs.arena][bs.boss_idx]
        boss_dmg = boss.atk
        boss_crit = random.random() < 0.01
        if boss_crit:
            boss_dmg = int(boss_dmg * 1.5)
        bs.player_hp -= boss_dmg
        if bs.player_hp <= 0:
            bs.player_hp = 0
            cur_coins = int(u["coins"] or 0)
            loss_pct = random.randint(7, 30)
            loss = int(cur_coins * loss_pct / 100)
            db.update_user(tg_id, coins=max(0, cur_coins - loss))
            ACTIVE_BATTLES.pop(tg_id, None)
            ACTIVE_BATTLES_BY_MSG.pop((bs.chat_id, bs.msg_id), None)
            await _safe_edit_cb(
                cb,
                f"☠ Ты пал в бою с {boss.name}.\nПотеряно монет: {fmt_num(loss)} ({loss_pct}%).\nПопробуй снова!",
            )
            await cb.answer("☠ Поражение!")
            return

        log_lines.append(f"👾 Босс ударил: {fmt_num(boss_dmg)} урона{' (крит!)' if boss_crit else ''}")
        log_lines.append("")
        hp_line = f"❤️ Ты: [{fmt_num(bs.player_hp)}/{fmt_num(bs.player_max_hp)}]"
        if regen_heal > 0:
            hp_line += f" 💞 +{fmt_num(regen_heal)} HP"
        log_lines.append(hp_line)
        log_lines.append(f"👾 Босс: [{fmt_num(bs.boss_hp)}/{fmt_num(bs.boss_max_hp)}]")

        await _safe_edit_cb(cb, _battle_view(bs, log_lines), reply_markup=_battle_kb())
        await cb.answer()




# ─────────────────────────────────────────────
#  ДАНЖ
# ─────────────────────────────────────────────
@router.message(Command("dungeon"))
@router.message(F.text.lower().in_({"данж", "данжен"}))
async def cmd_dungeon(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    if message.chat.type != ChatType.PRIVATE:
        await message.answer("🗺 Данж доступен только в ЛС.")
        return
    tg_id = int(u["tg_id"])
    now = time.time()
    last = DUNGEON_LOCKS.get(tg_id, 0)
    if now - last < 3:
        await message.answer("⏳ Подожди немного перед новым данжем.")
        return
    if tg_id in ACTIVE_DUNGEONS:
        await message.answer("🗺 Данж уже идёт! Используй кнопки в сообщении.")
        return
    mode = _today_dungeon_mode()
    arena = int(u["arena"] or 1)
    msg = await message.answer("🗺 Загрузка данжа...")
    ds = DungeonState(tg_id, mode, arena, msg.message_id, msg.chat.id)
    # Генерируем первую волну
    ds.wave = 1
    ds.enemy_max_hp = int(1800 + (ds.wave ** 2.25) * 180 + arena * 2200)
    ds.enemy_hp = ds.enemy_max_hp
    ds.enemy_atk = int(40 + ds.wave * 14 + arena * 26)
    ACTIVE_DUNGEONS[tg_id] = ds
    ACTIVE_DUNGEONS_BY_MSG[(msg.chat.id, msg.message_id)] = tg_id
    DUNGEON_LOCKS[tg_id] = now
    await _safe_edit(msg, _dungeon_view(ds), reply_markup=_dungeon_kb())


def _dungeon_apply_rewards(ds: DungeonState, u) -> tuple[int, int, dict]:
    """Считает награды за волну. Возвращает (gold, magic, shards_dict)."""
    wave = ds.wave
    arena = ds.arena
    ring_mult = _ring_bonus_mult(u)
    aura_mult = _aura_gold_mult(u)
    vip_mult = _vip_gold_mult(u)
    wave_gold = int((32 + wave * 8 + arena * 22) * (1 + wave * 0.025))
    if ds.mode == "greed":
        wave_gold *= 2
    wave_gold = int(wave_gold * ring_mult * aura_mult * vip_mult * 0.85)
    magic = 0
    shards: dict[int, int] = {}
    shard_mult = 1.2 if int(u["vip_lvl"] or 0) >= 2 else 1.0

    wd = date.today().weekday()
    if wd == 2 and ds.mode == "greed":
        pass  # x2 уже учтено в формуле

    if ds.mode == "tomb":
        if random.random() < 0.22:
            s = random.choices(range(1, 6), weights=SHARD_WEIGHTS)[0]
            shards[s] = shards.get(s, 0) + 1
            if shard_mult > 1 and random.random() < 0.2:
                shards[s] = shards.get(s, 0) + 1
    elif ds.mode == "grot":
        magic = random.randint(1, 3)
    elif ds.mode == "chaos":
        if random.random() < 0.28:
            s = random.choices(range(1, 6), weights=SHARD_WEIGHTS)[0]
            shards[s] = shards.get(s, 0) + 1
            if shard_mult > 1 and random.random() < 0.2:
                shards[s] = shards.get(s, 0) + 1
        if random.random() < 0.55:
            magic = random.randint(1, 2)
    return wave_gold, magic, shards


@router.callback_query(F.data.startswith("dungeon:"))
async def cb_dungeon(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    tg_id = int(u["tg_id"])
    action = cb.data.split(":")[1]
    ds = ACTIVE_DUNGEONS.get(tg_id)
    if not ds:
        await cb.answer("Данж не найден.", show_alert=True)
        return

    if action == "exit":
        # Выход — сохраняем награды
        await _dungeon_end(cb, ds, u, tg_id)
        return

    if action == "refresh":
        elapsed = int(time.time() - ds.started_at)
        if elapsed >= 600:
            await _dungeon_end(cb, ds, u, tg_id)
            return
        await _safe_edit_cb(cb, _dungeon_view(ds), reply_markup=_dungeon_kb())
        await cb.answer()
        return

    if action == "attack":
        elapsed = int(time.time() - ds.started_at)
        if elapsed >= 600:
            await _dungeon_end(cb, ds, u, tg_id)
            return

        # Атака волны
        player_dmg = _calc_player_damage(u)
        ds.enemy_hp -= player_dmg

        if ds.enemy_hp <= 0:
            # Волна пройдена
            gold, magic, shards = _dungeon_apply_rewards(ds, u)
            ds.gold += gold
            ds.magic += magic
            for k, v in shards.items():
                ds.shards[k] = ds.shards.get(k, 0) + v
            ds.note = f"✅ Волна {ds.wave} пройдена! +{fmt_num(gold)}🪙"
            ds.wave += 1
            if ds.wave > ds.max_waves:
                await _dungeon_end(cb, ds, u, tg_id)
                return
            # Следующая волна
            ds.enemy_max_hp = int(1800 + (ds.wave ** 2.25) * 180 + ds.arena * 2200)
            ds.enemy_hp = ds.enemy_max_hp
            ds.enemy_atk = int(40 + ds.wave * 14 + ds.arena * 26)
        else:
            ds.note = f"⚔️ Твой удар: -{fmt_num(player_dmg)}"

        await _safe_edit_cb(cb, _dungeon_view(ds), reply_markup=_dungeon_kb())
        await cb.answer()


async def _dungeon_end(cb: CallbackQuery, ds: DungeonState, u, tg_id: int):
    ACTIVE_DUNGEONS.pop(tg_id, None)
    ACTIVE_DUNGEONS_BY_MSG.pop((ds.chat_id, ds.msg_id), None)
    # Начисляем награды
    coins = int(u["coins"] or 0) + ds.gold
    magic = int(u["magic_coins"] or 0) + ds.magic
    updates = {"coins": coins, "magic_coins": magic}
    # Осколки
    for k, v in ds.shards.items():
        col = f"shard_{k}"
        updates[col] = int(u[col] or 0) + v
    db.update_user(tg_id, **updates)
    text = _dungeon_finish_text(ds)
    await _safe_edit_cb(cb, text)
    await cb.answer("🗺 Данж завершён!")


# ─────────────────────────────────────────────
#  АРЕНА (ПЕРЕХОД)
# ─────────────────────────────────────────────
@router.message(Command("arena"))
@router.message(F.text.lower() == "арена")
async def cmd_arena(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    tg_id = int(u["tg_id"])
    arena = int(u["arena"] or 1)
    boss_progress = int(u["boss_progress"] or 0)
    if boss_progress < 3:
        need = 3 - boss_progress
        await message.answer(
            f"🏟 Для перехода на арену {arena + 1} нужно убить всех 3 боссов арены {arena}.\n"
            f"Убито: {boss_progress}/3. Осталось: {need}."
        )
        return
    if arena >= gd.max_arena():
        await message.answer(f"🏟 Ты уже на максимальной арене ({arena})!")
        return
    new_arena = arena + 1
    db.update_user(tg_id, arena=new_arena, boss_progress=0)
    await message.answer(
        f"🏟 Переход на арену {new_arena}: {gd.arena_title(new_arena)}!\n"
        f"🌫 {gd.arena_mood(new_arena)}"
    )


# ─────────────────────────────────────────────
#  РЕБЁРТ
# ─────────────────────────────────────────────
@router.message(Command("rebirth"))
@router.message(F.text.lower().in_({"реберт", "ребёрт"}))
async def cmd_rebirth(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    tg_id = int(u["tg_id"])
    rebirth_count = int(u["rebirth_count"] or 0)
    cost = int(100000 * (2.5 ** rebirth_count))
    coins = int(u["coins"] or 0)
    if coins < cost:
        await message.answer(
            f"♻️ Ребёрт стоит {fmt_num(cost)} 🪙\n"
            f"У тебя: {fmt_num(coins)} 🪙\n"
            f"Не хватает: {fmt_num(cost - coins)} 🪙"
        )
        return
    # Подтверждение
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"✅ Ребёрт за {fmt_num(cost)} 🪙", callback_data=f"rebirth_confirm:{cost}"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="rebirth_cancel"),
    ]])
    await message.answer(
        f"♻️ Ребёрт #{rebirth_count + 1}\n"
        f"Стоимость: {fmt_num(cost)} 🪙\n"
        f"• Монеты → 0\n• Арена → 1\n• Сила → 0\n• Боссы → 0\n"
        f"• Множитель урона: x{float(u['rebirth_mult'] or 1.0) * 1.25:.2f}\n\n"
        f"Подтвердить?",
        reply_markup=kb,
    )


@router.callback_query(F.data.startswith("rebirth_confirm:"))
async def cb_rebirth_confirm(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    tg_id = int(u["tg_id"])
    cost = int(cb.data.split(":")[1])
    coins = int(u["coins"] or 0)
    if coins < cost:
        await cb.answer("❌ Недостаточно монет.", show_alert=True)
        return
    rebirth_count = int(u["rebirth_count"] or 0)
    new_mult = float(u["rebirth_mult"] or 1.0) * 1.25
    new_rank = min(int(u["rank_idx"] or 0) + 1, len(gd.RANKS) - 1)
    db.update_user(tg_id,
                   coins=0, arena=1, boss_progress=0, power=0,
                   rebirth_count=rebirth_count + 1,
                   rebirth_mult=new_mult,
                   rank_idx=new_rank,
                   )
    rank_name = gd.RANKS[new_rank]
    await _safe_edit_cb(cb,
                        f"♻️ Ребёрт #{rebirth_count + 1} выполнен!\n"
                        f"🏅 Новый ранг: {rank_name}\n"
                        f"💢 Множитель урона: x{new_mult:.2f}"
                        )
    await cb.answer("♻️ Ребёрт!")


@router.callback_query(F.data == "rebirth_cancel")
async def cb_rebirth_cancel(cb: CallbackQuery):
    await _safe_edit_cb(cb, "♻️ Ребёрт отменён.")
    await cb.answer()


# ─────────────────────────────────────────────
#  ЕЖЕДНЕВНЫЙ БОНУС
# ─────────────────────────────────────────────
@router.message(F.text.lower().in_({"еб", "еж", "ежедневка", "ежедневный бонус", "бонус"}))
@router.message(Command("daily"))
async def cmd_daily(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    tg_id = int(u["tg_id"])
    now = int(time.time())
    last = int(u["last_daily_claim"] or 0)
    if now - last < 86400:
        remain = 86400 - (now - last)
        h = remain // 3600
        m = (remain % 3600) // 60
        await message.answer(f"🎁 Следующий бонус через {h}ч {m}м.")
        return
    rank_idx = int(u["rank_idx"] or 0)
    reward = int(500 * (1 + rank_idx * 0.5))
    db.update_user(tg_id,
                   coins=int(u["coins"] or 0) + reward,
                   last_daily_claim=now,
                   )
    await message.answer(f"🎁 Ежедневный бонус: +{fmt_num(reward)} 🪙")


# ─────────────────────────────────────────────
#  КАЗИНО
# ─────────────────────────────────────────────
@router.message(Command("casino"))
@router.message(F.text.lower().regexp(r'^(казино|каз)\b'))
async def cmd_casino(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return

    parts = message.text.strip().split()
    if len(parts) < 4:
        await message.answer(
            "🎰 Казино\n"
            "Формат: каз [валюта] [ставка] [цвет]\n"
            "Пример: каз монеты 10000 🔴\n"
            "Цвета: ⚪ 🟢 🔵 🟣 🔴"
        )
        return

    color_token = parts[-1]
    bet_token = parts[-2]
    currency_token = " ".join(parts[1:-2]).strip().lower()

    if not bet_token.isdigit():
        await message.answer("❌ Ставка должна быть положительным числом.")
        return

    bet = int(bet_token)
    if bet <= 0:
        await message.answer("❌ Ставка должна быть больше 0.")
        return

    chosen_color = _normalize_color_token(color_token)
    if not chosen_color:
        await message.answer("❌ Неизвестный цвет. Доступно: ⚪ 🟢 🔵 🟣 🔴")
        return

    currency_map = {
        "монеты": ("coins", "🪙 Монеты"),
        "монета": ("coins", "🪙 Монеты"),
        "coins": ("coins", "🪙 Монеты"),
        "маг": ("magic_coins", "🔯 Маг. монеты"),
        "маг монеты": ("magic_coins", "🔯 Маг. монеты"),
        "магические монеты": ("magic_coins", "🔯 Маг. монеты"),
        "magic": ("magic_coins", "🔯 Маг. монеты"),
        "magic_coins": ("magic_coins", "🔯 Маг. монеты"),
        "эссенция": ("essence", "💠 Эссенция"),
        "эсс": ("essence", "💠 Эссенция"),
        "essence": ("essence", "💠 Эссенция"),
    }
    if currency_token not in currency_map:
        await message.answer("❌ Валюта: монеты | маг монеты | эссенция")
        return

    field, label = currency_map[currency_token]
    balance = int(u[field] or 0)
    if balance < bet:
        await message.answer(
            f"❌ Недостаточно средств.\n{label}: {fmt_num(balance)}\nНужно: {fmt_num(bet)}"
        )
        return

    rolled_color = random.choice(CASINO_COLORS)
    win = chosen_color == rolled_color

    new_balance = balance - bet
    payout = 0
    if win:
        payout = bet * 5
        new_balance += payout

    db.update_user(int(u["tg_id"]), **{field: new_balance})

    if win:
        await message.answer(
            f"🎰 Казино\n"
            f"Твой цвет: {chosen_color} ({CASINO_COLOR_NAMES[chosen_color]})\n"
            f"Выпал цвет: {rolled_color} ({CASINO_COLOR_NAMES[rolled_color]})\n"
            f"🏆 Победа! Выплата: +{fmt_num(payout)}\n"
            f"{label}: {fmt_num(new_balance)}"
        )
    else:
        await message.answer(
            f"🎰 Казино\n"
            f"Твой цвет: {chosen_color} ({CASINO_COLOR_NAMES[chosen_color]})\n"
            f"Выпал цвет: {rolled_color} ({CASINO_COLOR_NAMES[rolled_color]})\n"
            f"💸 Проигрыш. Потеряно: -{fmt_num(bet)}\n"
            f"{label}: {fmt_num(new_balance)}"
        )


# ─────────────────────────────────────────────
#  ЛАВКА ДЖИННА
# ─────────────────────────────────────────────
@router.message(Command("jinn"))
@router.message(F.text.lower().in_({"лавка", "джинн", "🛒 лавка джинна"}))
async def cmd_jinn(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    if not _jinn_open_for_user(u):
        await message.answer(
            f"🧞 Лавка Джинна закрыта.\n"
            f"Откроется сегодня на 1 час (точное время скрыто).\n"
            f"📣 За 3 минуты придёт уведомление."
        )
        return
    magic = int(u["magic_coins"] or 0)
    text = f"🧞 Лавка Джинна\n{SEP}\n🔯 Маг. монет: {fmt_num(magic)}\nВыбери ауру:"
    await message.answer(text, reply_markup=_jinn_kb(u))


@router.callback_query(F.data.startswith("jinn_buy:"))
async def cb_jinn_buy(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    if not _jinn_open_for_user(u):
        await cb.answer("🧞 Лавка закрыта.", show_alert=True)
        return
    aura_key = cb.data.split(":")[1]
    if aura_key not in gd.AURA_CATALOG:
        await cb.answer("❌ Аура не найдена.", show_alert=True)
        return
    data = gd.AURA_CATALOG[aura_key]
    tg_id = int(u["tg_id"])
    if int(_row_get(u, f"aura_{aura_key}", 0) or 0):
        await cb.answer("✅ Аура уже куплена.", show_alert=True)
        return
    magic = int(u["magic_coins"] or 0)
    if magic < data["cost"]:
        await cb.answer(f"❌ Нужно {data['cost']} 🔯, у тебя {magic}.", show_alert=True)
        return
    db.update_user(tg_id, **{
        f"aura_{aura_key}": 1,
        "magic_coins": magic - data["cost"],
    })
    u2 = db.get_user(tg_id)
    magic2 = int(u2["magic_coins"] or 0)
    await _safe_edit_cb(cb,
                        f"🧞 Лавка Джинна\n{SEP}\n🔯 Маг. монет: {fmt_num(magic2)}\nВыбери ауру:",
                        reply_markup=_jinn_kb(u2),
                        )
    await cb.answer(f"✅ Куплена {data['name']}!", show_alert=True)


@router.callback_query(F.data == "jinn_close")
async def cb_jinn_close(cb: CallbackQuery):
    await _safe_edit_cb(cb, "🧞 Лавка закрыта.")
    await cb.answer()


# ─────────────────────────────────────────────
#  ПОМОЩЬ
# ─────────────────────────────────────────────
@router.message(Command("help"))
@router.message(F.text.lower().in_({"помощь", "хелп"}))
async def cmd_help(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    help_html = f"<blockquote expandable>{escape(_help_text())}</blockquote>"
    await message.answer(help_html, parse_mode=ParseMode.HTML)


# ─────────────────────────────────────────────
#  ИВЕНТ
# ─────────────────────────────────────────────
@router.message(Command("event"))
@router.message(F.text.lower().in_({"ивент", "событие"}))
async def cmd_event(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    await message.answer(_event_text(u))


# ─────────────────────────────────────────────
#  ДОНАТ
# ─────────────────────────────────────────────
@router.message(Command("donate"))
@router.message(F.text.lower() == "донат")
async def cmd_donate(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    lines = [
        "💠 Донат-магазин",
        SEP_BAR,
        "Здесь можно купить эссенцию тьмы и открыть VIP-привилегии.",
        "1 рубль = 1 эссенция.",
        "",
        "Выбери раздел ниже:",
        "• Джинн: ауры за магические монеты",
        "• Привилегии: VIP-уровни и их цены",
    ]
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🧞 Джинн", callback_data="donate:jinn"),
            InlineKeyboardButton(text="👑 Привилегии", callback_data="donate:vip"),
        ],
        [InlineKeyboardButton(text="✖ Закрыть", callback_data="donate:close")],
    ])
    await message.answer("\n".join(lines), reply_markup=kb)


@router.callback_query(F.data == "donate:jinn")
async def cb_donate_jinn(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    status = "🟢 Открыта" if _jinn_open_for_user(u) else "🔴 Закрыта"
    text = (
        f"🧞 Лавка Джинна\n{SEP_BAR}\n"
        f"Статус: {status}\n"
        "В лавке покупаются ауры за магические монеты.\n"
        "Команда для входа: лавка"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀ Назад", callback_data="donate:back")],
    ])
    await _safe_edit_cb(cb, text, reply_markup=kb)
    await cb.answer()


@router.callback_query(F.data == "donate:vip")
async def cb_donate_vip(cb: CallbackQuery):
    ok, _ = await _check_cb_access(cb)
    if not ok:
        return
    lines = [
        "👑 VIP-привилегии",
        SEP_BAR,
        f"[E] Пробужденный — {VIP_COSTS[1]} 💠",
        "  └ Открытие кейсов: до 50 за раз",
        f"[C] Следопыт — {VIP_COSTS[2]} 💠",
        "  └ Открытие кейсов: до 100 за раз",
        f"[A] Мастер — {VIP_COSTS[3]} 💠",
        "  └ Открытие кейсов: до 500 за раз",
        f"[S] Превосходный — {VIP_COSTS[4]} 💠",
        "  └ Открытие кейсов: до 1000 за раз",
        f"[👑] Monarch — {VIP_COSTS[5]} 💠",
        "  └ Открытие кейсов: до 10000 за раз",
        "",
        "Для покупки напиши администратору.",
    ]
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀ Назад", callback_data="donate:back")],
    ])
    await _safe_edit_cb(cb, "\n".join(lines), reply_markup=kb)
    await cb.answer()


@router.callback_query(F.data == "donate:back")
async def cb_donate_back(cb: CallbackQuery):
    ok, _ = await _check_cb_access(cb)
    if not ok:
        return
    lines = [
        "💠 Донат-магазин",
        SEP_BAR,
        "Здесь можно купить эссенцию тьмы и открыть VIP-привилегии.",
        "1 рубль = 1 эссенция.",
        "",
        "Выбери раздел ниже:",
        "• Джинн: ауры за магические монеты",
        "• Привилегии: VIP-уровни и их цены",
    ]
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🧞 Джинн", callback_data="donate:jinn"),
            InlineKeyboardButton(text="👑 Привилегии", callback_data="donate:vip"),
        ],
        [InlineKeyboardButton(text="✖ Закрыть", callback_data="donate:close")],
    ])
    await _safe_edit_cb(cb, "\n".join(lines), reply_markup=kb)
    await cb.answer()


@router.callback_query(F.data == "donate:close")
async def cb_donate_close(cb: CallbackQuery):
    await _safe_edit_cb(cb, "💠 Донат-меню закрыто.")
    await cb.answer()


# ─────────────────────────────────────────────
#  ПРОМОКОД
# ─────────────────────────────────────────────
@router.message(Command("promo"))
@router.message(F.text.lower().startswith("промо "))
async def cmd_promo(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    tg_id = int(u["tg_id"])

    # Создатель — открывает меню создания промо
    if _is_creator(u):
        parts = message.text.strip().split()
        if len(parts) == 1:  # просто /promo
            PROMO_CTX[tg_id] = {"step": "type", "rewards": []}
            await message.answer(
                "🎫 Создание промокода\nВыбери тип награды:",
                reply_markup=_promo_type_kb(),
            )
            return

    # Активация промокода
    parts = message.text.strip().split()
    code = parts[-1].upper() if len(parts) >= 2 else ""
    if not code:
        await message.answer("Использование: промо КОД или /promo КОД")
        return

    promo = db.get_promo(code)
    now = int(time.time())
    if not promo:
        await message.answer("❌ Промокод не найден.")
        return
    if promo["expires_at"] < now:
        await message.answer("❌ Промокод истёк.")
        return
    uses = db.get_promo_uses_count(promo["id"])
    if uses >= promo["max_uses"]:
        await message.answer("❌ Промокод использован максимальное количество раз.")
        return
    if not db.mark_promo_use(promo["id"], tg_id):
        await message.answer("❌ Ты уже использовал этот промокод.")
        return

    rewards = db.get_promo_rewards(int(promo["id"]))
    updates, reward_lines = _apply_promo_rewards(u, rewards)
    db.update_user(tg_id, **updates)
    if reward_lines:
        await message.answer("✅ Промокод активирован!\n" + "\n".join(reward_lines))
    else:
        await message.answer("✅ Промокод активирован!")


# Коллбэки создания промо
@router.callback_query(F.data.startswith("promo_type:"))
async def cb_promo_type(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    if not _is_creator(u):
        await cb.answer("Нет доступа.", show_alert=True)
        return
    type_key = cb.data.split(":")[1]
    tg_id = int(u["tg_id"])
    ctx = PROMO_CTX.get(tg_id, {"rewards": []})
    ctx.update({"step": "amount", "type_key": type_key})
    PROMO_CTX[tg_id] = ctx
    type_label = dict(PROMO_TYPES).get(type_key, type_key)
    await _safe_edit_cb(cb,
                        f"🎫 Промокод — {type_label}\nВыбери количество:",
                        reply_markup=_promo_amount_kb(type_key),
                        )
    await cb.answer()


@router.callback_query(F.data.startswith("promo_amount:"))
async def cb_promo_amount(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    if not _is_creator(u):
        return
    amount = int(cb.data.split(":")[1])
    tg_id = int(u["tg_id"])
    ctx = PROMO_CTX.get(tg_id, {})
    type_key = ctx.get("type_key", "coins")
    reward_value = int(amount) if not type_key.startswith("percent") else 0
    reward_percent = int(amount) if type_key.startswith("percent") else 0
    reward_obj = {
        "reward_type": type_key,
        "reward_value": reward_value,
        "reward_percent": reward_percent,
    }
    rewards = list(ctx.get("rewards", []))
    rewards.append(reward_obj)
    ctx["rewards"] = rewards
    ctx["step"] = "post_reward"
    PROMO_CTX[tg_id] = ctx
    type_label = dict(PROMO_TYPES).get(type_key, type_key)
    await _safe_edit_cb(cb,
                        f"✅ Добавлено: {_promo_reward_text(type_key, amount)}\n"
                        f"Сейчас наград: {len(rewards)}\n\n"
                        "Что дальше?",
                        reply_markup=_promo_finalize_kb(),
                        )
    await cb.answer()


@router.callback_query(F.data == "promo_more")
async def cb_promo_more(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    if not _is_creator(u):
        return
    ctx = PROMO_CTX.get(cb.from_user.id, {"rewards": []})
    ctx["step"] = "type"
    PROMO_CTX[cb.from_user.id] = ctx
    await _safe_edit_cb(cb, "🎫 Добавь следующую награду:\nВыбери тип:", reply_markup=_promo_type_kb())
    await cb.answer()


@router.callback_query(F.data == "promo_next_uses")
async def cb_promo_next_uses(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    if not _is_creator(u):
        return
    ctx = PROMO_CTX.get(cb.from_user.id, {})
    rewards = ctx.get("rewards", [])
    if not rewards:
        await cb.answer("Добавь хотя бы одну награду.", show_alert=True)
        return
    ctx["step"] = "uses"
    PROMO_CTX[cb.from_user.id] = ctx
    await _safe_edit_cb(
        cb,
        f"🎫 Наград в промо: {len(rewards)}\nВыбери макс. кол-во использований:",
        reply_markup=_promo_uses_kb("coins", 1),
    )
    await cb.answer()


@router.callback_query(F.data.startswith("promo_uses:"))
async def cb_promo_uses(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    if not _is_creator(u):
        return
    uses = int(cb.data.split(":")[1])
    tg_id = int(u["tg_id"])
    ctx = PROMO_CTX.get(tg_id, {})
    rewards = list(ctx.get("rewards", []))
    if not rewards:
        await cb.answer("Добавь хотя бы одну награду.", show_alert=True)
        return
    ctx["uses"] = uses
    ctx["step"] = "duration"
    PROMO_CTX[tg_id] = ctx
    await _safe_edit_cb(cb,
                        f"🎫 Наград: {len(rewards)}\n"
                        f"👥 Использований: {uses}\n"
                        f"Выбери время действия промокода:",
                        reply_markup=_promo_duration_kb(),
                        )
    await cb.answer()


@router.callback_query(F.data.startswith("promo_dur:"))
async def cb_promo_duration(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    if not _is_creator(u):
        return
    tg_id = int(u["tg_id"])
    ctx = PROMO_CTX.pop(tg_id, {})
    rewards = list(ctx.get("rewards", []))
    uses = int(ctx.get("uses", 1) or 1)
    if not rewards:
        await cb.answer("Нет наград для промокода.", show_alert=True)
        return

    dur = int(cb.data.split(":")[1])
    import string
    code = "".join(random.choices(string.ascii_uppercase + string.digits, k=8))
    expires = int(time.time()) + dur

    # Базовая запись + набор наград (новая схема promo_rewards)
    promo_id = db.create_promo(code, expires, uses, tg_id, reward_type="coins", reward_value=0, reward_percent=0)
    for rw in rewards:
        db.add_promo_reward(
            promo_id,
            str(_row_get(rw, "reward_type", "coins") or "coins"),
            int(_row_get(rw, "reward_value", 0) or 0),
            int(_row_get(rw, "reward_percent", 0) or 0),
        )

    reward_lines = []
    for rw in rewards:
        rt = str(_row_get(rw, "reward_type", "coins") or "coins")
        val = int(_row_get(rw, "reward_percent", 0) or 0) if rt.startswith("percent") else int(_row_get(rw, "reward_value", 0) or 0)
        reward_lines.append(_promo_reward_text(rt, val))
    preview = "\n".join(f"• {x}" for x in reward_lines)

    await _safe_edit_cb(
        cb,
        f"✅ Промокод создан!\n"
        f"📋 Код: <code>промо {code}</code>\n"
        f"👥 Использований: {uses}\n"
        f"⏱ До: {datetime.fromtimestamp(expires).strftime('%d.%m.%Y %H:%M')}\n\n"
        f"🎁 Награды:\n{preview}",
        parse_mode=ParseMode.HTML,
    )

    if bot_instance is not None:
        broadcast_reward = ", ".join(reward_lines[:3]) + (" ..." if len(reward_lines) > 3 else "")
        await _broadcast_promo_and_pin(bot_instance, promo_id, code, broadcast_reward, uses, expires)
    await cb.answer("Промокод создан")


@router.callback_query(F.data == "promo_cancel")
async def cb_promo_cancel(cb: CallbackQuery):
    PROMO_CTX.pop(cb.from_user.id, None)
    await _safe_edit_cb(cb, "🎫 Создание промокода отменено.")
    await cb.answer()


@router.callback_query(F.data == "promo_back_type")
async def cb_promo_back_type(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    if not _is_creator(u):
        return
    ctx = PROMO_CTX.get(cb.from_user.id, {"rewards": []})
    ctx["step"] = "type"
    PROMO_CTX[cb.from_user.id] = ctx
    await _safe_edit_cb(cb, "🎫 Создание промокода\nВыбери тип:", reply_markup=_promo_type_kb())
    await cb.answer()


@router.callback_query(F.data == "promo_back_amount")
async def cb_promo_back_amount(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    if not _is_creator(u):
        return
    ctx = PROMO_CTX.get(cb.from_user.id, {})
    type_key = ctx.get("type_key", "coins")
    await _safe_edit_cb(cb,
                        f"🎫 Выбери количество:",
                        reply_markup=_promo_amount_kb(type_key),
                        )
    await cb.answer()


@router.callback_query(F.data == "promo_back_uses")
async def cb_promo_back_uses(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    if not _is_creator(u):
        return
    ctx = PROMO_CTX.get(cb.from_user.id, {})
    rewards = list(ctx.get("rewards", []))
    await _safe_edit_cb(
        cb,
        f"🎫 Наград в промо: {len(rewards)}\nВыбери макс. кол-во использований:",
        reply_markup=_promo_uses_kb("coins", 1),
    )
    await cb.answer()


# ─────────────────────────────────────────────
#  ВОССТАНОВЛЕНИЕ КЛАВИАТУРЫ
# ─────────────────────────────────────────────
@router.message(Command("restore_keyboard"))
async def cmd_restore_kb(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    if message.chat.type != ChatType.PRIVATE:
        return
    await message.answer("⌨️ Клавиатура восстановлена.", reply_markup=main_kb())


# ─────────────────────────────────────────────
#  МОДЕРАЦИЯ: /bb /bub /mute /unmute
# ─────────────────────────────────────────────
def _parse_duration(s: str) -> int:
    """Парсит '10m', '2h', '1d' в секунды."""
    s = s.strip().lower()
    if s.endswith("m"):
        return int(s[:-1]) * 60
    if s.endswith("h"):
        return int(s[:-1]) * 3600
    if s.endswith("d"):
        return int(s[:-1]) * 86400
    return int(s) * 60


def _case_field_from_token(token: str) -> str:
    t = (token or "").strip().lower()
    afk_alias = {
        "об": "afk_common",
        "ред": "afk_rare",
        "эп": "afk_epic",
        "лег": "afk_legendary",
        "мифч": "afk_mythic",
    }
    if t in afk_alias:
        return afk_alias[t]
    import re
    m = re.match(r"^ко([1-9]|1[0-5])$", t)
    if m:
        return f"weapon_cases_a{int(m.group(1))}"
    m = re.match(r"^кп([1-9]|1[0-5])$", t)
    if m:
        return f"pet_cases_a{int(m.group(1))}"
    return ""


@router.message(Command("bb"))
async def cmd_ban(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    if not _can_moderate(u):
        return
    target_id = None
    if message.reply_to_message:
        target_id = message.reply_to_message.from_user.id
    else:
        parts = message.text.split()
        if len(parts) >= 2:
            try:
                target_id = int(parts[1])
            except Exception:
                pass
    if not target_id:
        await message.answer("Использование: /bb [id] или ответ на сообщение.")
        return
    if target_id in SUPER_ADMINS:
        await message.answer("🛡 Нельзя банить суперадминов.")
        return
    tu = db.get_user(target_id)
    if not tu:
        await message.answer("❌ Игрок не найден.")
        return
    db.update_user(target_id, banned=1)
    await message.answer(f"🚫 Игрок {target_id} забанен.")


@router.message(Command("bub"))
async def cmd_unban(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    if not _can_moderate(u):
        return
    target_id = None
    if message.reply_to_message:
        target_id = message.reply_to_message.from_user.id
    else:
        parts = message.text.split()
        if len(parts) >= 2:
            try:
                target_id = int(parts[1])
            except Exception:
                pass
    if not target_id:
        await message.answer("Использование: /bub [id]")
        return
    db.update_user(target_id, banned=0)
    await message.answer(f"✅ Игрок {target_id} разбанен.")


@router.message(Command("mute"))
async def cmd_mute(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    if not _can_moderate(u):
        return
    target_id = None
    duration_str = "10m"
    if message.reply_to_message:
        target_id = message.reply_to_message.from_user.id
        parts = message.text.split()
        if len(parts) >= 2:
            duration_str = parts[1]
    else:
        parts = message.text.split()
        if len(parts) >= 2:
            try:
                target_id = int(parts[1])
            except Exception:
                pass
        if len(parts) >= 3:
            duration_str = parts[2]
    if not target_id:
        await message.answer("Использование: /mute [id] 10m")
        return
    if target_id in SUPER_ADMINS:
        await message.answer("🛡 Нельзя мутить суперадминов.")
        return
    try:
        secs = _parse_duration(duration_str)
    except Exception:
        secs = 600
    muted_until = int(time.time()) + secs
    db.update_user(target_id, muted_until=muted_until)
    await message.answer(f"🔇 Игрок {target_id} замучен на {secs // 60} мин.")


@router.message(Command("unmute"))
async def cmd_unmute(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    if not _can_moderate(u):
        return
    target_id = None
    if message.reply_to_message:
        target_id = message.reply_to_message.from_user.id
    else:
        parts = message.text.split()
        if len(parts) >= 2:
            try:
                target_id = int(parts[1])
            except Exception:
                pass
    if not target_id:
        await message.answer("Использование: /unmute [id]")
        return
    db.update_user(target_id, muted_until=0)
    await message.answer(f"🔊 Игрок {target_id} размучен.")


# ─────────────────────────────────────────────
#  /set — только создатель
# ─────────────────────────────────────────────
@router.message(Command("set"))
async def cmd_set(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    if not _is_creator(u):
        return
    parts = message.text.split()
    # /set валюта ЧИСЛО ID
    if len(parts) < 4:
        await message.answer(
            "Использование:\n"
            "/set монеты [число] [id]\n"
            "/set маг [число] [id]\n"
            "/set арена [число] [id]\n"
            "/set хп [число] [id]\n"
            "/set ранг [число] [id]\n"
            "/set vip [число] [id]\n"
            "/set эссенция [число] [id]\n"
            "/set кейсы [тип] [число] [id] (тип: ко1..ко15, кп1..кп15, об, ред, эп, лег, мифч)"
        )
        return
    field_raw = parts[1].lower()

    # /set кейсы ко1 10000 123
    if field_raw == "кейсы":
        if len(parts) < 5:
            await message.answer("❌ Использование: /set кейсы [тип] [число] [id]")
            return
        case_type = parts[2].lower()
        try:
            value = int(parts[3])
            target_id = int(parts[4])
        except Exception:
            await message.answer("❌ Неверный формат для кейсов.")
            return
        col = _case_field_from_token(case_type)
        if not col:
            await message.answer("❌ Неизвестный тип кейса. Пример: ко1, кп10, об, ред, эп, лег, мифч")
            return
        db.update_user(target_id, **{col: value})
        await message.answer(f"✅ {col} → {value} для {target_id}")
        return

    try:
        value = int(parts[2])
        target_id = int(parts[3])
    except Exception:
        await message.answer("❌ Неверный формат.")
        return
    field_map = {
        "монеты": "coins", "маг": "magic_coins", "арена": "arena",
        "хп": "hp_boost", "ранг": "rank_idx", "vip": "vip_lvl",
        "эссенция": "essence", "мощность": "power",
    }
    if field_raw in field_map:
        db.update_user(target_id, **{field_map[field_raw]: value})
        await message.answer(f"✅ {field_raw} → {value} для {target_id}")
    else:
        await message.answer("❌ Неизвестное поле.")


# ─────────────────────────────────────────────
#  /admin — ПАНЕЛЬ
# ─────────────────────────────────────────────
@router.message(Command("admin"))
async def cmd_admin(message: Message):
    ok, u = await _check_access(message)
    if not ok:
        return
    if not _is_creator(u):
        return
    tg_id = int(u["tg_id"])
    if tg_id not in ADMIN_CTX:
        ADMIN_CTX[tg_id] = {"action": "-", "value": "-", "target_id": "-"}
    await message.answer(
        _admin_view_text(ADMIN_CTX[tg_id]),
        reply_markup=_admin_kb(),
    )


@router.callback_query(F.data.startswith("adm_act:"))
async def cb_adm_act(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    if not _is_creator(u):
        await cb.answer("Нет доступа.", show_alert=True)
        return
    action = cb.data.split(":")[1]
    tg_id = int(u["tg_id"])
    ctx = ADMIN_CTX.get(tg_id, {"action": "-", "value": "-", "target_id": "-"})
    ctx["action"] = action
    ctx["value"] = "-"
    ADMIN_CTX[tg_id] = ctx

    # Джинн — без ввода
    if action in ("jinn_on", "jinn_off"):
        await _safe_edit_cb(cb, _admin_view_text(ctx), reply_markup=_admin_kb())
        await cb.answer()
        return

    await _safe_edit_cb(cb, _admin_view_text(ctx), reply_markup=_admin_kb())
    await cb.answer(f"Выбрано: {action}. Теперь введи значение и ID в чате.")


@router.callback_query(F.data == "adm_reset")
async def cb_adm_reset(cb: CallbackQuery):
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    if not _is_creator(u):
        return
    tg_id = int(u["tg_id"])
    ADMIN_CTX[tg_id] = {"action": "-", "value": "-", "target_id": "-"}
    await _safe_edit_cb(cb, _admin_view_text(ADMIN_CTX[tg_id]), reply_markup=_admin_kb())
    await cb.answer("Сброшено.")


@router.callback_query(F.data == "adm_confirm")
async def cb_adm_confirm(cb: CallbackQuery):
    global JINN_FORCED_UNTIL
    ok, u = await _check_cb_access(cb)
    if not ok:
        return
    if not _is_creator(u):
        return
    tg_id = int(u["tg_id"])
    ctx = ADMIN_CTX.get(tg_id, {})
    action = ctx.get("action", "-")
    value = ctx.get("value", "-")
    target_id = ctx.get("target_id", "-")

    if action == "jinn_on":
        JINN_FORCED_UNTIL = int(time.time()) + 3600
        ADMIN_CTX[tg_id] = {"action": "-", "value": "-", "target_id": "-"}
        await _safe_edit_cb(cb, "🧞 Джинн принудительно открыт на 1 час!", reply_markup=_admin_kb())
        await cb.answer("Джинн ВКЛ")
        return

    if action == "jinn_off":
        JINN_FORCED_UNTIL = 0
        ADMIN_CTX[tg_id] = {"action": "-", "value": "-", "target_id": "-"}
        await _safe_edit_cb(cb, "🌑 Джинн принудительно закрыт.", reply_markup=_admin_kb())
        await cb.answer("Джинн ВЫКЛ")
        return

    if target_id == "-" or value == "-":
        await cb.answer("❌ Не задан target_id или значение.", show_alert=True)
        return

    try:
        target_id = int(target_id)
    except Exception:
        await cb.answer("❌ Неверный ID.", show_alert=True)
        return

    if target_id in SUPER_ADMINS and action in ("ban", "mute"):
        await cb.answer("🛡 Нельзя.", show_alert=True)
        return

    tu = db.get_user(target_id)
    if not tu and action not in ("unban", "unmute"):
        await cb.answer("❌ Игрок не найден.", show_alert=True)
        return

    result_msg = "✅ Готово."
    try:
        if action == "coins":
            db.update_user(target_id, coins=int(value))
        elif action == "essence":
            db.update_user(target_id, essence=int(value))
        elif action == "cases":
            raw = str(value).strip()
            if "=" not in raw:
                raise ValueError("Для кейсов формат: коN=число или кпN=число или об=число")
            token, amount_s = raw.split("=", 1)
            col = _case_field_from_token(token)
            if not col:
                raise ValueError("Неизвестный тип кейса")
            db.update_user(target_id, **{col: int(amount_s)})
        elif action == "rank_idx":
            db.update_user(target_id, rank_idx=min(int(value), len(gd.RANKS) - 1))
        elif action == "vip_lvl":
            db.update_user(target_id, vip_lvl=min(int(value), 5))
        elif action == "rebirth_count":
            db.update_user(target_id, rebirth_count=int(value))
        elif action == "arena":
            db.update_user(target_id, arena=min(max(int(value), 1), gd.max_arena()))
        elif action == "hp_boost":
            db.update_user(target_id, hp_boost=int(value))
        elif action == "admin_role":
            db.update_user(target_id, admin_role=min(int(value), 5))
        elif action == "ring_level":
            lvl = min(int(value), 5)
            db.update_user(target_id, ring_level=lvl, active_ring_level=lvl)
        elif action == "aura":
            aura_key = str(value).strip()
            if aura_key in gd.AURA_CATALOG:
                db.update_user(target_id, **{f"aura_{aura_key}": 1, "active_aura": aura_key})
            elif aura_key == "clear":
                db.update_user(target_id, active_aura="")
        elif action == "profile_note":
            db.update_user(target_id, profile_note=str(value))
        elif action == "ban":
            db.update_user(target_id, banned=1)
        elif action == "unban":
            db.update_user(target_id, banned=0)
        elif action == "mute":
            secs = _parse_duration(str(value))
            db.update_user(target_id, muted_until=int(time.time()) + secs)
        elif action == "unmute":
            db.update_user(target_id, muted_until=0)
        elif action == "reset":
            # Полный сброс — сохраняем только ник
            nick = str(tu["nickname"] or "") if tu else ""
            db.update_user(target_id,
                           coins=1000, arena=1, boss_progress=0, power=0,
                           rebirth_count=0, rebirth_mult=1.0, rank_idx=0,
                           afk_common=0, afk_rare=0, afk_epic=0,
                           afk_legendary=0, afk_mythic=0,
                           weapon_cases_a1=0, weapon_cases_a2=0,
                           weapon_cases_a3=0, weapon_cases_a4=0, weapon_cases_a5=0,
                           weapon_cases_a6=0, weapon_cases_a7=0, weapon_cases_a8=0,
                           weapon_cases_a9=0, weapon_cases_a10=0, weapon_cases_a11=0,
                           weapon_cases_a12=0, weapon_cases_a13=0, weapon_cases_a14=0,
                           weapon_cases_a15=0,
                           pet_cases_a1=0, pet_cases_a2=0, pet_cases_a3=0,
                           pet_cases_a4=0, pet_cases_a5=0, pet_cases_a6=0,
                           pet_cases_a7=0, pet_cases_a8=0, pet_cases_a9=0,
                           pet_cases_a10=0, pet_cases_a11=0, pet_cases_a12=0,
                           pet_cases_a13=0, pet_cases_a14=0, pet_cases_a15=0,
                           magic_coins=0, essence=0,
                           ring_level=0, active_ring_level=0,
                           shard_1=0, shard_2=0, shard_3=0, shard_4=0, shard_5=0,
                           aura_regen=0, aura_fortune=0, aura_master=0,
                           aura_hunter=0, aura_wrath=0, active_aura="",
                           vip_lvl=0, hp_boost=0, total_boss_kills=0,
                           equipped_weapon_id=0, equipped_pet_id=0,
                           banned=0, muted_until=0, admin_role=0,
                           profile_note="", last_daily_claim=0,
                           training_active=0, training_until=0,
                           nickname=nick,
                           )
            # Удаляем инвентарь
            import sqlite3 as _sq
            con = _sq.connect("bot.db", timeout=30)
            con.execute("DELETE FROM inventory WHERE tg_id = ?", (target_id,))
            con.commit()
            con.close()
            result_msg = f"🔄 Полный сброс игрока {target_id} выполнен."
    except Exception as e:
        log.error(f"adm_confirm error: {e}")
        await cb.answer(f"❌ Ошибка: {e}", show_alert=True)
        return

    ADMIN_CTX[tg_id] = {"action": "-", "value": "-", "target_id": "-"}
    await _safe_edit_cb(cb, result_msg, reply_markup=_admin_kb())
    await cb.answer("✅ Выполнено.")


# ─────────────────────────────────────────────
#  ВВОД ЗНАЧЕНИЙ ДЛЯ АДМИНКИ (текстовый)
# ─────────────────────────────────────────────
@router.message(lambda m: bool(m.text) and m.from_user is not None and ADMIN_CTX.get(m.from_user.id, {}).get("action", "-") != "-")
async def handle_admin_input(message: Message):
    tg_id = message.from_user.id
    ctx = ADMIN_CTX.get(tg_id)
    if not ctx or ctx.get("action", "-") == "-":
        return
    u = db.get_user(tg_id)
    if not u or not _is_creator(u):
        return
    text = message.text.strip()
    # Формат: "ЗНАЧЕНИЕ ID" или просто "ЗНАЧЕНИЕ" если ID уже задан
    parts = text.split()
    action = ctx.get("action", "-")

    if action in ("jinn_on", "jinn_off"):
        return

    if action == "profile_note":
        ctx["value"] = text
        if ctx.get("target_id", "-") == "-" and len(parts) >= 1:
            pass  # ждём ID
    elif len(parts) >= 2:
        ctx["value"] = parts[0]
        try:
            ctx["target_id"] = int(parts[-1])
        except Exception:
            pass
    elif len(parts) == 1:
        if parts[0].isdigit() and ctx.get("target_id", "-") == "-":
            ctx["target_id"] = int(parts[0])
        else:
            ctx["value"] = parts[0]

    ADMIN_CTX[tg_id] = ctx
    await message.answer(
        _admin_view_text(ctx) + "\n\nНажми ✅ Подтвердить в панели /admin"
    )


# ─────────────────────────────────────────────
#  ГРУППЫ — АЛИАСЫ
# ─────────────────────────────────────────────
GROUP_ALIASES = {
    "проф": cmd_profile,
    "профиль": cmd_profile,
    "трен": cmd_train,
    "тренировка": cmd_train,
    "к": cmd_cases,
    "кейсы": cmd_cases,
    "инв": cmd_inventory,
    "инвентарь": cmd_inventory,
    "син": cmd_synth,
    "синтез": cmd_synth,
    "арена": cmd_arena,
    "реберт": cmd_rebirth,
    "ребёрт": cmd_rebirth,
    "экип": cmd_loadout,
    "экипировка": cmd_loadout,
    "ивент": cmd_event,
    "событие": cmd_event,
    "помощь": cmd_help,
    "хелп": cmd_help,
    "донат": cmd_donate,
    "каз": cmd_casino,
    "казино": cmd_casino,
    "миры": cmd_worlds,
    "крафт": cmd_craft,
    "еб": cmd_daily,
    "еж": cmd_daily,
    "ежедневка": cmd_daily,
    "бонус": cmd_daily,
}


# ─────────────────────────────────────────────
#  ФОНОВЫЕ ЗАДАЧИ
# ─────────────────────────────────────────────
async def _jinn_notifier(bot: Bot):
    """Уведомляет всех игроков за 3 минуты до открытия лавки Джинна."""
    global JINN_PREALERT_SENT
    while True:
        try:
            day_key = date.today().isoformat()
            cur_hour = datetime.now().hour
            cur_minute = datetime.now().minute
            users = db.list_users_for_notify()
            for row in users:
                tg_id = int(row["tg_id"])
                if int(row["banned"] or 0):
                    continue
                u = db.get_user(tg_id)
                if not u:
                    continue
                hour = int(u["trader_hour"] or -1)
                today = str(u["trader_day"] or "")
                if today != day_key:
                    hour = db.ensure_trader_hour(tg_id, day_key)
                if hour < 0:
                    continue
                # За 3 минуты до открытия (cur_hour == hour - 1 и cur_minute >= 57)
                # или cur_hour == hour и cur_minute < 3
                alert_key = (tg_id, day_key, hour)
                if alert_key in JINN_PREALERT_SENT:
                    continue
                opens_in_secs = (hour * 3600) - (cur_hour * 3600 + cur_minute * 60 + datetime.now().second)
                if 0 < opens_in_secs <= 180:
                    JINN_PREALERT_SENT.add(alert_key)
                    try:
                        await bot.send_message(
                            tg_id,
                            "📣 Джинн Аззар скоро появится в лавке.\nОсталось меньше 3 минут."
                        )
                    except Exception:
                        pass
        except Exception as e:
            log.warning(f"jinn_notifier error: {e}")
        await asyncio.sleep(30)


async def _cleanup_battles():
    """Очищает зависшие бои (старше 10 минут)."""
    while True:
        try:
            now = time.time()
            to_remove = [uid for uid, bs in list(ACTIVE_BATTLES.items()) if now - bs.last_regen > 600]
            for uid in to_remove:
                bs = ACTIVE_BATTLES.pop(uid, None)
                if bs:
                    ACTIVE_BATTLES_BY_MSG.pop((bs.chat_id, bs.msg_id), None)
        except Exception as e:
            log.warning(f"cleanup_battles error: {e}")
        await asyncio.sleep(60)


async def _cleanup_dungeons():
    """Завершает данжи по таймауту."""
    while True:
        try:
            now = time.time()
            expired = [uid for uid, ds in list(ACTIVE_DUNGEONS.items()) if now - ds.started_at > 660]
            for uid in expired:
                ds = ACTIVE_DUNGEONS.pop(uid, None)
                if ds:
                    ACTIVE_DUNGEONS_BY_MSG.pop((ds.chat_id, ds.msg_id), None)
                    u = db.get_user(uid)
                    if u:
                        updates = {
                            "coins": int(u["coins"] or 0) + ds.gold,
                            "magic_coins": int(u["magic_coins"] or 0) + ds.magic,
                        }
                        for k, v in ds.shards.items():
                            updates[f"shard_{k}"] = int(_row_get(u, f"shard_{k}", 0) or 0) + v
                        db.update_user(uid, **updates)
                        try:
                            await bot_instance.send_message(
                                uid,
                                f"⏱ Данж завершён по таймауту!\n"
                                f"🌊 Волн: {ds.wave}/50\n"
                                f"🪙 +{fmt_num(ds.gold)} | 🔯 +{fmt_num(ds.magic)}"
                            )
                        except Exception:
                            pass
        except Exception as e:
            log.warning(f"cleanup_dungeons error: {e}")
        await asyncio.sleep(30)


async def _promo_unpin_worker(bot: Bot):
    """Открепляет рассылку промокода после истечения срока действия."""
    while True:
        try:
            expired_rows = db.list_expired_active_promo_broadcasts(int(time.time()))
            for row in expired_rows:
                bid = int(row["id"])
                chat_id = int(row["chat_id"])
                msg_id = int(row["message_id"])
                try:
                    await bot.unpin_chat_message(chat_id=chat_id, message_id=msg_id)
                except Exception:
                    pass
                db.deactivate_promo_broadcast(bid)
        except Exception as e:
            log.warning(f"promo_unpin_worker error: {e}")
        await asyncio.sleep(60)


# ─────────────────────────────────────────────
#  ЗАПУСК БОТА
# ─────────────────────────────────────────────
bot_instance: Bot = None


async def main():
    global bot_instance
    settings = load_settings()
    db.init_db()
    log.info("БД инициализирована.")

    bot = Bot(token=settings.bot_token, default=None)
    bot_instance = bot
    dp = Dispatcher()
    dp.include_router(router)

    # Команды бота (публичные)
    await bot.set_my_commands([
        BotCommand(command="start", description="Запуск"),
        BotCommand(command="profile", description="Профиль"),
        BotCommand(command="train", description="Тренировка"),
        BotCommand(command="cases", description="Кейсы"),
        BotCommand(command="inventory", description="Инвентарь"),
        BotCommand(command="dungeon", description="Данж"),
        BotCommand(command="help", description="Помощь"),
        BotCommand(command="event", description="Ивент"),
        BotCommand(command="daily", description="Ежедневный бонус"),
        BotCommand(command="casino", description="Казино"),
        BotCommand(command="arena", description="Арена"),
        BotCommand(command="rebirth", description="Ребёрт"),
        BotCommand(command="craft", description="Крафт"),
        BotCommand(command="donate", description="Донат"),
    ])

    # Фоновые задачи
    loop = asyncio.get_event_loop()
    loop.create_task(_jinn_notifier(bot))
    loop.create_task(_cleanup_battles())
    loop.create_task(_cleanup_dungeons())
    loop.create_task(_promo_unpin_worker(bot))

    log.info("Бот запущен.")
    retry_delay = 5
    while True:
        try:
            await dp.start_polling(bot, allowed_updates=["message", "callback_query"])
        except TelegramNetworkError as e:
            log.warning(f"Сетевая ошибка: {e}. Переподключение через {retry_delay}с...")
            await asyncio.sleep(retry_delay)
            retry_delay = min(retry_delay * 2, 60)
        except Exception as e:
            log.error(f"Критическая ошибка polling: {e}")
            log.error(traceback.format_exc())
            await asyncio.sleep(retry_delay)
        else:
            retry_delay = 5


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Бот остановлен пользователем.")
    except Exception as e:
        print(f"\n{'=' * 50}")
        print(f"КРИТИЧЕСКАЯ ОШИБКА: {e}")
        print('=' * 50)
        traceback.print_exc()
        print('=' * 50)
        input("\nНажми Enter для выхода...")