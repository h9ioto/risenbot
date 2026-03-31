import sqlite3
import time
from pathlib import Path

DB_PATH = Path("bot.db")


def _connect():
    con = sqlite3.connect(str(DB_PATH), timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("PRAGMA temp_store=MEMORY")
    con.execute("PRAGMA cache_size=-8000")
    return con


def _ensure_column(con, table, name, ddl):
    cols = {r[1] for r in con.execute("PRAGMA table_info(" + table + ")").fetchall()}
    if name not in cols:
        con.execute("ALTER TABLE " + table + " ADD COLUMN " + name + " " + ddl)


def init_db():
    with _connect() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS users (
                tg_id INTEGER PRIMARY KEY,
                username TEXT NOT NULL,
                nickname TEXT NOT NULL DEFAULT '',
                coins INTEGER NOT NULL DEFAULT 1000,
                arena INTEGER NOT NULL DEFAULT 1,
                boss_progress INTEGER NOT NULL DEFAULT 0,
                power INTEGER NOT NULL DEFAULT 0,
                last_train_time INTEGER NOT NULL DEFAULT 0,
                training_active INTEGER NOT NULL DEFAULT 0,
                training_until INTEGER NOT NULL DEFAULT 0,
                rebirth_count INTEGER NOT NULL DEFAULT 0,
                rebirth_mult REAL NOT NULL DEFAULT 1.0,
                rank_idx INTEGER NOT NULL DEFAULT 0,
                afk_common INTEGER NOT NULL DEFAULT 0,
                afk_rare INTEGER NOT NULL DEFAULT 0,
                afk_epic INTEGER NOT NULL DEFAULT 0,
                afk_legendary INTEGER NOT NULL DEFAULT 0,
                afk_mythic INTEGER NOT NULL DEFAULT 0,
                weapon_cases_a1 INTEGER NOT NULL DEFAULT 0,
                weapon_cases_a2 INTEGER NOT NULL DEFAULT 0,
                weapon_cases_a3 INTEGER NOT NULL DEFAULT 0,
                weapon_cases_a4 INTEGER NOT NULL DEFAULT 0,
                weapon_cases_a5 INTEGER NOT NULL DEFAULT 0,
                weapon_cases_a6 INTEGER NOT NULL DEFAULT 0,
                weapon_cases_a7 INTEGER NOT NULL DEFAULT 0,
                weapon_cases_a8 INTEGER NOT NULL DEFAULT 0,
                weapon_cases_a9 INTEGER NOT NULL DEFAULT 0,
                weapon_cases_a10 INTEGER NOT NULL DEFAULT 0,
                weapon_cases_a11 INTEGER NOT NULL DEFAULT 0,
                weapon_cases_a12 INTEGER NOT NULL DEFAULT 0,
                weapon_cases_a13 INTEGER NOT NULL DEFAULT 0,
                weapon_cases_a14 INTEGER NOT NULL DEFAULT 0,
                weapon_cases_a15 INTEGER NOT NULL DEFAULT 0,
                pet_cases_a1 INTEGER NOT NULL DEFAULT 0,
                pet_cases_a2 INTEGER NOT NULL DEFAULT 0,
                pet_cases_a3 INTEGER NOT NULL DEFAULT 0,
                pet_cases_a4 INTEGER NOT NULL DEFAULT 0,
                pet_cases_a5 INTEGER NOT NULL DEFAULT 0,
                pet_cases_a6 INTEGER NOT NULL DEFAULT 0,
                pet_cases_a7 INTEGER NOT NULL DEFAULT 0,
                pet_cases_a8 INTEGER NOT NULL DEFAULT 0,
                pet_cases_a9 INTEGER NOT NULL DEFAULT 0,
                pet_cases_a10 INTEGER NOT NULL DEFAULT 0,
                pet_cases_a11 INTEGER NOT NULL DEFAULT 0,
                pet_cases_a12 INTEGER NOT NULL DEFAULT 0,
                pet_cases_a13 INTEGER NOT NULL DEFAULT 0,
                pet_cases_a14 INTEGER NOT NULL DEFAULT 0,
                pet_cases_a15 INTEGER NOT NULL DEFAULT 0,
                banned INTEGER NOT NULL DEFAULT 0,
                muted_until INTEGER NOT NULL DEFAULT 0,
                admin_role INTEGER NOT NULL DEFAULT 0,
                profile_note TEXT NOT NULL DEFAULT '',
                equipped_weapon_id INTEGER NOT NULL DEFAULT 0,
                equipped_pet_id INTEGER NOT NULL DEFAULT 0,
                hp_boost INTEGER NOT NULL DEFAULT 0,
                total_boss_kills INTEGER NOT NULL DEFAULT 0,
                magic_coins INTEGER NOT NULL DEFAULT 0,
                ring_level INTEGER NOT NULL DEFAULT 0,
                active_ring_level INTEGER NOT NULL DEFAULT 0,
                shard_1 INTEGER NOT NULL DEFAULT 0,
                shard_2 INTEGER NOT NULL DEFAULT 0,
                shard_3 INTEGER NOT NULL DEFAULT 0,
                shard_4 INTEGER NOT NULL DEFAULT 0,
                shard_5 INTEGER NOT NULL DEFAULT 0,
                aura_regen INTEGER NOT NULL DEFAULT 0,
                aura_fortune INTEGER NOT NULL DEFAULT 0,
                aura_master INTEGER NOT NULL DEFAULT 0,
                aura_hunter INTEGER NOT NULL DEFAULT 0,
                aura_wrath INTEGER NOT NULL DEFAULT 0,
                active_aura TEXT NOT NULL DEFAULT '',
                vip_lvl INTEGER NOT NULL DEFAULT 0,
                essence INTEGER NOT NULL DEFAULT 0,
                trader_day TEXT NOT NULL DEFAULT '',
                trader_hour INTEGER NOT NULL DEFAULT -1,
                last_daily_claim INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL DEFAULT 0
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS inventory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id INTEGER NOT NULL,
                type TEXT NOT NULL,
                name TEXT NOT NULL,
                level INTEGER NOT NULL DEFAULT 1,
                bonus INTEGER NOT NULL DEFAULT 0,
                count INTEGER NOT NULL DEFAULT 1,
                in_bank INTEGER NOT NULL DEFAULT 0
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS promos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                expires_at INTEGER NOT NULL,
                max_uses INTEGER NOT NULL,
                reward_type TEXT NOT NULL DEFAULT 'coins',
                reward_value INTEGER NOT NULL DEFAULT 0,
                reward_percent INTEGER NOT NULL DEFAULT 0,
                created_by INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS promo_uses (
                promo_id INTEGER NOT NULL,
                tg_id INTEGER NOT NULL,
                used_at INTEGER NOT NULL,
                UNIQUE(promo_id, tg_id)
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS promo_broadcasts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                promo_id INTEGER NOT NULL,
                chat_id INTEGER NOT NULL,
                message_id INTEGER NOT NULL,
                active INTEGER NOT NULL DEFAULT 1
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS promo_rewards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                promo_id INTEGER NOT NULL,
                reward_type TEXT NOT NULL,
                reward_value INTEGER NOT NULL DEFAULT 0,
                reward_percent INTEGER NOT NULL DEFAULT 0
            )
        """)

        required = {
            "nickname": "TEXT NOT NULL DEFAULT ''",
            "training_active": "INTEGER NOT NULL DEFAULT 0",
            "training_until": "INTEGER NOT NULL DEFAULT 0",
            "banned": "INTEGER NOT NULL DEFAULT 0",
            "muted_until": "INTEGER NOT NULL DEFAULT 0",
            "admin_role": "INTEGER NOT NULL DEFAULT 0",
            "profile_note": "TEXT NOT NULL DEFAULT ''",
            "equipped_weapon_id": "INTEGER NOT NULL DEFAULT 0",
            "equipped_pet_id": "INTEGER NOT NULL DEFAULT 0",
            "hp_boost": "INTEGER NOT NULL DEFAULT 0",
            "total_boss_kills": "INTEGER NOT NULL DEFAULT 0",
            "magic_coins": "INTEGER NOT NULL DEFAULT 0",
            "ring_level": "INTEGER NOT NULL DEFAULT 0",
            "active_ring_level": "INTEGER NOT NULL DEFAULT 0",
            "shard_1": "INTEGER NOT NULL DEFAULT 0",
            "shard_2": "INTEGER NOT NULL DEFAULT 0",
            "shard_3": "INTEGER NOT NULL DEFAULT 0",
            "shard_4": "INTEGER NOT NULL DEFAULT 0",
            "shard_5": "INTEGER NOT NULL DEFAULT 0",
            "aura_regen": "INTEGER NOT NULL DEFAULT 0",
            "aura_fortune": "INTEGER NOT NULL DEFAULT 0",
            "aura_master": "INTEGER NOT NULL DEFAULT 0",
            "aura_hunter": "INTEGER NOT NULL DEFAULT 0",
            "aura_wrath": "INTEGER NOT NULL DEFAULT 0",
            "active_aura": "TEXT NOT NULL DEFAULT ''",
            "vip_lvl": "INTEGER NOT NULL DEFAULT 0",
            "essence": "INTEGER NOT NULL DEFAULT 0",
            "trader_day": "TEXT NOT NULL DEFAULT ''",
            "trader_hour": "INTEGER NOT NULL DEFAULT -1",
            "last_daily_claim": "INTEGER NOT NULL DEFAULT 0",
            "created_at": "INTEGER NOT NULL DEFAULT 0",
            "boss_progress": "INTEGER NOT NULL DEFAULT 0",
            "rebirth_count": "INTEGER NOT NULL DEFAULT 0",
            "rebirth_mult": "REAL NOT NULL DEFAULT 1.0",
            "rank_idx": "INTEGER NOT NULL DEFAULT 0",
        }
        for i in range(1, 16):
            required["weapon_cases_a" + str(i)] = "INTEGER NOT NULL DEFAULT 0"
            required["pet_cases_a" + str(i)] = "INTEGER NOT NULL DEFAULT 0"
        for k in ["afk_common", "afk_rare", "afk_epic", "afk_legendary", "afk_mythic"]:
            required[k] = "INTEGER NOT NULL DEFAULT 0"

        for col, ddl in required.items():
            _ensure_column(con, "users", col, ddl)

        _ensure_column(con, "promos", "reward_type", "TEXT NOT NULL DEFAULT 'coins'")
        _ensure_column(con, "promos", "reward_value", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(con, "promos", "reward_percent", "INTEGER NOT NULL DEFAULT 0")

        _ensure_column(con, "promo_broadcasts", "active", "INTEGER NOT NULL DEFAULT 1")

        _ensure_column(con, "inventory", "level", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(con, "inventory", "count", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(con, "inventory", "in_bank", "INTEGER NOT NULL DEFAULT 0")

        con.execute(
            "UPDATE users SET active_ring_level = ring_level WHERE active_ring_level = 0 AND ring_level > 0"
        )

        con.execute("CREATE INDEX IF NOT EXISTS idx_inventory_owner ON inventory(tg_id)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_inventory_owner_type_bank ON inventory(tg_id, type, in_bank)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_inventory_owner_bonus ON inventory(tg_id, bonus)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_users_ban_mute ON users(banned, muted_until)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_promo_broadcasts_active ON promo_broadcasts(active)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_promo_rewards_promo ON promo_rewards(promo_id)")


def create_user(tg_id, username):
    now = int(time.time())
    with _connect() as con:
        con.execute(
            "INSERT OR IGNORE INTO users (tg_id, username, created_at, last_train_time) VALUES (?, ?, ?, ?)",
            (tg_id, username, now, now),
        )


def get_user(tg_id):
    with _connect() as con:
        return con.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,)).fetchone()


def list_users_for_notify():
    with _connect() as con:
        return con.execute(
            "SELECT tg_id, admin_role, banned, muted_until FROM users"
        ).fetchall()


def update_user(tg_id, **fields):
    if not fields:
        return
    keys = list(fields.keys())
    q = ", ".join([k + " = ?" for k in keys])
    vals = [fields[k] for k in keys] + [tg_id]
    with _connect() as con:
        con.execute("UPDATE users SET " + q + " WHERE tg_id = ?", vals)


def full_reset_user(tg_id):
    with _connect() as con:
        row = con.execute("SELECT nickname FROM users WHERE tg_id = ?", (tg_id,)).fetchone()
        nick = row["nickname"] if row else ""
        con.execute("DELETE FROM inventory WHERE tg_id = ?", (tg_id,))
        now = int(time.time())
        con.execute("""
            UPDATE users SET
                coins = 1000,
                arena = 1,
                boss_progress = 0,
                power = 0,
                last_train_time = ?,
                training_active = 0,
                training_until = 0,
                rebirth_count = 0,
                rebirth_mult = 1.0,
                rank_idx = 0,
                afk_common = 0,
                afk_rare = 0,
                afk_epic = 0,
                afk_legendary = 0,
                afk_mythic = 0,
                weapon_cases_a1 = 0, weapon_cases_a2 = 0, weapon_cases_a3 = 0,
                weapon_cases_a4 = 0, weapon_cases_a5 = 0, weapon_cases_a6 = 0,
                weapon_cases_a7 = 0, weapon_cases_a8 = 0, weapon_cases_a9 = 0,
                weapon_cases_a10 = 0, weapon_cases_a11 = 0, weapon_cases_a12 = 0,
                weapon_cases_a13 = 0, weapon_cases_a14 = 0, weapon_cases_a15 = 0,
                pet_cases_a1 = 0, pet_cases_a2 = 0, pet_cases_a3 = 0,
                pet_cases_a4 = 0, pet_cases_a5 = 0, pet_cases_a6 = 0,
                pet_cases_a7 = 0, pet_cases_a8 = 0, pet_cases_a9 = 0,
                pet_cases_a10 = 0, pet_cases_a11 = 0, pet_cases_a12 = 0,
                pet_cases_a13 = 0, pet_cases_a14 = 0, pet_cases_a15 = 0,
                equipped_weapon_id = 0,
                equipped_pet_id = 0,
                hp_boost = 0,
                total_boss_kills = 0,
                magic_coins = 0,
                ring_level = 0,
                active_ring_level = 0,
                shard_1 = 0, shard_2 = 0, shard_3 = 0, shard_4 = 0, shard_5 = 0,
                aura_regen = 0, aura_fortune = 0, aura_master = 0,
                aura_hunter = 0, aura_wrath = 0,
                active_aura = '',
                vip_lvl = 0,
                essence = 0,
                trader_day = '',
                trader_hour = -1,
                last_daily_claim = 0,
                profile_note = '',
                banned = 0,
                muted_until = 0,
                nickname = ?
            WHERE tg_id = ?
        """, (now, nick, tg_id))


def add_case_count(tg_id, case_key, delta=1):
    col = "afk_" + case_key
    with _connect() as con:
        con.execute("UPDATE users SET " + col + " = " + col + " + ? WHERE tg_id = ?", (max(0, delta), tg_id))


def consume_case_count(tg_id, case_key, count):
    count = max(1, count)
    col = "afk_" + case_key
    with _connect() as con:
        row = con.execute("SELECT " + col + " as c FROM users WHERE tg_id = ?", (tg_id,)).fetchone()
        if not row or row["c"] < count:
            return False
        con.execute("UPDATE users SET " + col + " = " + col + " - ? WHERE tg_id = ?", (count, tg_id))
        return True


def add_inventory_item(tg_id, item_type, name, level, bonus, count=1):
    with _connect() as con:
        _upsert_inventory_in_con(con, tg_id, item_type, name, level, bonus, count)


def _upsert_inventory_in_con(con, tg_id, item_type, name, level, bonus, count=1):
    row = con.execute(
        "SELECT id, count FROM inventory WHERE tg_id = ? AND type = ? AND name = ? AND level = ? AND bonus = ? AND in_bank = 0",
        (tg_id, item_type, name, level, bonus),
    ).fetchone()
    if row:
        con.execute("UPDATE inventory SET count = ? WHERE id = ?", (int(row["count"]) + int(count), row["id"]))
    else:
        con.execute(
            "INSERT INTO inventory (tg_id, type, name, level, bonus, count) VALUES (?, ?, ?, ?, ?, ?)",
            (tg_id, item_type, name, level, bonus, count),
        )


def get_inventory_item(tg_id, item_id):
    with _connect() as con:
        return con.execute(
            "SELECT * FROM inventory WHERE tg_id = ? AND id = ?",
            (tg_id, item_id),
        ).fetchone()


def consume_inventory_item(tg_id, item_id, count):
    count = max(1, int(count))
    with _connect() as con:
        row = con.execute(
            "SELECT id, count FROM inventory WHERE tg_id = ? AND id = ?",
            (tg_id, item_id),
        ).fetchone()
        if not row or int(row["count"]) < count:
            return False
        left = int(row["count"]) - count
        if left <= 0:
            con.execute("DELETE FROM inventory WHERE id = ?", (item_id,))
            con.execute(
                "UPDATE users SET equipped_weapon_id = CASE WHEN equipped_weapon_id = ? THEN 0 ELSE equipped_weapon_id END, equipped_pet_id = CASE WHEN equipped_pet_id = ? THEN 0 ELSE equipped_pet_id END WHERE tg_id = ?",
                (item_id, item_id, tg_id),
            )
        else:
            con.execute("UPDATE inventory SET count = ? WHERE id = ?", (left, item_id))
        return True


def inventory_list(tg_id, limit=500):
    with _connect() as con:
        return con.execute(
            "SELECT * FROM inventory WHERE tg_id = ? ORDER BY bonus DESC, id DESC LIMIT ?",
            (tg_id, limit),
        ).fetchall()


def inventory_banked_list(tg_id, limit=500):
    with _connect() as con:
        return con.execute(
            "SELECT * FROM inventory WHERE tg_id = ? AND in_bank = 1 ORDER BY bonus DESC, id DESC LIMIT ?",
            (tg_id, limit),
        ).fetchall()


def inventory_equipped_bonus(tg_id, item_type):
    with _connect() as con:
        user = con.execute("SELECT equipped_weapon_id, equipped_pet_id FROM users WHERE tg_id = ?", (tg_id,)).fetchone()
        if not user:
            return 0
        eq_id = int(user["equipped_weapon_id"] if item_type == "weapon" else user["equipped_pet_id"])
        if eq_id > 0:
            row = con.execute(
                "SELECT bonus FROM inventory WHERE id = ? AND tg_id = ? AND type = ?",
                (eq_id, tg_id, item_type),
            ).fetchone()
            if row and row["bonus"] is not None:
                return int(row["bonus"])
        row = con.execute(
            "SELECT id, bonus FROM inventory WHERE tg_id = ? AND type = ? AND in_bank = 0 ORDER BY bonus DESC, id DESC LIMIT 1",
            (tg_id, item_type),
        ).fetchone()
        if not row:
            return 0
        if item_type == "weapon":
            con.execute("UPDATE users SET equipped_weapon_id = ? WHERE tg_id = ?", (int(row["id"]), tg_id))
        else:
            con.execute("UPDATE users SET equipped_pet_id = ? WHERE tg_id = ?", (int(row["id"]), tg_id))
        return int(row["bonus"])


def set_equipped_item(tg_id, item_type, item_id):
    with _connect() as con:
        row = con.execute(
            "SELECT id FROM inventory WHERE tg_id = ? AND id = ? AND type = ? AND in_bank = 0",
            (tg_id, item_id, item_type),
        ).fetchone()
        if not row:
            return False
        field = "equipped_weapon_id" if item_type == "weapon" else "equipped_pet_id"
        con.execute("UPDATE users SET " + field + " = ? WHERE tg_id = ?", (item_id, tg_id))
        return True


def set_inventory_bank(tg_id, item_id, to_bank):
    with _connect() as con:
        row = con.execute("SELECT id FROM inventory WHERE tg_id = ? AND id = ?", (tg_id, item_id)).fetchone()
        if not row:
            return False
        if to_bank:
            con.execute(
                "UPDATE users SET equipped_weapon_id = CASE WHEN equipped_weapon_id = ? THEN 0 ELSE equipped_weapon_id END, equipped_pet_id = CASE WHEN equipped_pet_id = ? THEN 0 ELSE equipped_pet_id END WHERE tg_id = ?",
                (item_id, item_id, tg_id),
            )
        val = 1 if to_bank else 0
        con.execute("UPDATE inventory SET in_bank = ? WHERE id = ? AND tg_id = ?", (val, item_id, tg_id))
        return True


def synth_by_item_id(tg_id, item_id, requested_count):
    requested_count = max(3, int(requested_count or 3))
    with _connect() as con:
        row = con.execute(
            "SELECT * FROM inventory WHERE tg_id = ? AND id = ?",
            (tg_id, item_id),
        ).fetchone()
        if not row:
            return None
        if int(row["in_bank"]) == 1:
            return None
        level = int(row["level"])
        if level >= 3:
            return None
        current_count = int(row["count"])
        usable = min(current_count, requested_count)
        merges = usable // 3
        if merges <= 0:
            return None

        used_count = merges * 3
        left = current_count - used_count
        if left <= 0:
            con.execute("DELETE FROM inventory WHERE id = ?", (item_id,))
            con.execute(
                "UPDATE users SET equipped_weapon_id = CASE WHEN equipped_weapon_id = ? THEN 0 ELSE equipped_weapon_id END, equipped_pet_id = CASE WHEN equipped_pet_id = ? THEN 0 ELSE equipped_pet_id END WHERE tg_id = ?",
                (item_id, item_id, tg_id),
            )
        else:
            con.execute("UPDATE inventory SET count = ? WHERE id = ?", (left, item_id))

        mul = 2.5 if level == 1 else (6.0 / 2.5)
        new_level = level + 1
        new_bonus = int(round(int(row["bonus"]) * mul))
        _upsert_inventory_in_con(con, tg_id, row["type"], row["name"], new_level, new_bonus, merges)
        return {
            "name": row["name"],
            "new_level": new_level,
            "new_bonus": new_bonus,
            "created_count": merges,
            "used_count": used_count,
            "left_count": max(0, left),
        }


def upgrade_three_to_one(tg_id):
    with _connect() as con:
        row = con.execute(
            """
            SELECT id
            FROM inventory
            WHERE tg_id = ? AND in_bank = 0 AND level < 3 AND count >= 3
            ORDER BY bonus DESC, id DESC
            LIMIT 1
            """,
            (tg_id,),
        ).fetchone()
    if not row:
        return None
    return synth_by_item_id(tg_id, int(row["id"]), 3)


def create_promo(code, expires_at, max_uses, created_by, reward_type="coins", reward_value=0, reward_percent=0):
    with _connect() as con:
        cur = con.execute(
            "INSERT INTO promos (code, expires_at, max_uses, reward_type, reward_value, reward_percent, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (code.upper(), expires_at, max_uses, reward_type, reward_value, reward_percent, created_by, int(time.time())),
        )
        return int(cur.lastrowid)


def add_promo_reward(promo_id, reward_type, reward_value=0, reward_percent=0):
    with _connect() as con:
        con.execute(
            "INSERT INTO promo_rewards (promo_id, reward_type, reward_value, reward_percent) VALUES (?, ?, ?, ?)",
            (promo_id, reward_type, int(reward_value), int(reward_percent)),
        )


def get_promo_rewards(promo_id):
    with _connect() as con:
        rows = con.execute(
            "SELECT reward_type, reward_value, reward_percent FROM promo_rewards WHERE promo_id = ? ORDER BY id",
            (promo_id,),
        ).fetchall()
        if rows:
            return rows
        # Фолбэк для старых промо из одной награды.
        old = con.execute(
            "SELECT reward_type, reward_value, reward_percent FROM promos WHERE id = ?",
            (promo_id,),
        ).fetchone()
        return [old] if old else []


def add_promo_broadcast(promo_id, chat_id, message_id):
    with _connect() as con:
        con.execute(
            "INSERT INTO promo_broadcasts (promo_id, chat_id, message_id, active) VALUES (?, ?, ?, 1)",
            (promo_id, chat_id, message_id),
        )


def list_expired_active_promo_broadcasts(now_ts):
    with _connect() as con:
        return con.execute(
            """
            SELECT pb.id, pb.chat_id, pb.message_id
            FROM promo_broadcasts pb
            JOIN promos p ON p.id = pb.promo_id
            WHERE pb.active = 1 AND p.expires_at <= ?
            """,
            (int(now_ts),),
        ).fetchall()


def deactivate_promo_broadcast(broadcast_id):
    with _connect() as con:
        con.execute(
            "UPDATE promo_broadcasts SET active = 0 WHERE id = ?",
            (broadcast_id,),
        )


def get_promo(code):
    with _connect() as con:
        return con.execute("SELECT * FROM promos WHERE code = ?", (code.upper(),)).fetchone()


def get_promo_uses_count(promo_id):
    with _connect() as con:
        row = con.execute("SELECT COUNT(*) AS c FROM promo_uses WHERE promo_id = ?", (promo_id,)).fetchone()
        return int(row["c"])


def mark_promo_use(promo_id, tg_id):
    with _connect() as con:
        try:
            con.execute(
                "INSERT INTO promo_uses (promo_id, tg_id, used_at) VALUES (?, ?, ?)",
                (promo_id, tg_id, int(time.time())),
            )
            return True
        except sqlite3.IntegrityError:
            return False


def ensure_trader_hour(tg_id, day_key):
    with _connect() as con:
        row = con.execute("SELECT trader_day, trader_hour FROM users WHERE tg_id = ?", (tg_id,)).fetchone()
        if not row:
            return -1
        if str(row["trader_day"] or "") == day_key and int(row["trader_hour"] or -1) >= 0:
            return int(row["trader_hour"])
        seed = abs(hash(str(tg_id) + ":" + day_key))
        hour = seed % 24
        con.execute("UPDATE users SET trader_day = ?, trader_hour = ? WHERE tg_id = ?", (day_key, hour, tg_id))
        return hour