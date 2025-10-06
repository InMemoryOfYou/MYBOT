# database_manager.py (Adapted for Marzban with trial bug fix)
import sqlite3
from datetime import datetime, timedelta
import logging
from typing import Dict, List, Optional, Tuple, Union

import config

DB_NAME = config.DB_NAME
logger = logging.getLogger(__name__)


def create_connection(db_file: str, timeout: int) -> sqlite3.Connection:
    """Creates and returns a SQLite database connection."""
    try:
        # check_same_thread=False is necessary for telegram.ext compatibility
        conn = sqlite3.connect(db_file, check_same_thread=False, timeout=timeout)
        # Set row_factory to return results as dictionaries
        conn.row_factory = sqlite3.Row
        # Enable WAL mode for better performance with concurrent reads/writes
        conn.execute("PRAGMA journal_mode=WAL;")
        logger.info(
            f"Database connection to {db_file} established with WAL mode and timeout={timeout}s."
        )
        return conn
    except sqlite3.Error as e:
        logger.critical(f"Database connection failed: {e}")
        raise


# Create a global connection object to avoid reopening it repeatedly
_conn = create_connection(DB_NAME, timeout=15)


def get_db_connection() -> sqlite3.Connection:
    """Returns the global database connection object."""
    return _conn


def init_db() -> None:
    """Initializes and updates the database schema."""
    conn = get_db_connection()
    with conn:
        cursor = conn.cursor()

        # --- Users table (with has_received_trial) ---
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY, telegram_id INTEGER UNIQUE NOT NULL, username TEXT,
                full_name TEXT, registration_date TEXT NOT NULL, referrer_id INTEGER,
                bonus_days_received INTEGER DEFAULT 0, had_paid_subscription BOOLEAN DEFAULT 0,
                attached_promo_code TEXT DEFAULT NULL,
                has_received_trial BOOLEAN DEFAULT 0
            )"""
        )

        # Safely add columns if missing
        user_columns = [
            col[1] for col in cursor.execute("PRAGMA table_info(users)").fetchall()
        ]
        if "attached_promo_code" not in user_columns:
            cursor.execute(
                "ALTER TABLE users ADD COLUMN attached_promo_code TEXT DEFAULT NULL"
            )
            logger.info("Column 'attached_promo_code' added to 'users' table.")
        if "has_received_trial" not in user_columns:
            cursor.execute(
                "ALTER TABLE users ADD COLUMN has_received_trial BOOLEAN DEFAULT 0"
            )
            logger.info("Column 'has_received_trial' added to 'users' table.")

        # --- Services table ---
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS services (
                id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, marzban_username TEXT UNIQUE NOT NULL,
                expiry_date TEXT NOT NULL, is_trial BOOLEAN DEFAULT 0, is_active BOOLEAN DEFAULT 1,
                last_renewal_type TEXT DEFAULT 'trial', expiration_notified BOOLEAN DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            )"""
        )

        # --- Payments table ---
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, username TEXT,
                payment_method TEXT NOT NULL, tariff_description TEXT NOT NULL,
                amount_rub REAL NOT NULL, payment_date TEXT NOT NULL
            )"""
        )

        # --- Promo codes table (updated) ---
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS promo_codes (
                id INTEGER PRIMARY KEY,
                code TEXT UNIQUE NOT NULL,
                promo_type TEXT NOT NULL DEFAULT 'discount',  -- 'discount' or 'bonus_days'
                discount_percent INTEGER DEFAULT 0,
                bonus_days INTEGER DEFAULT 0,
                target_segment TEXT NOT NULL,
                target_tariffs TEXT,  -- Comma-separated tariff keys, e.g., "1m,3m"
                max_uses INTEGER DEFAULT 0,
                uses_per_user INTEGER DEFAULT 1,
                valid_from TEXT,
                expires_at TEXT,
                owner_user_id INTEGER,  -- For personal codes
                current_uses INTEGER DEFAULT 0,
                is_active BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )

        # --- Promo code usages table ---
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS promo_code_usages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                promo_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                usage_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (promo_id) REFERENCES promo_codes (id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            )"""
        )

        # Safely add new columns to promo_codes if missing
        promo_columns = [
            col[1]
            for col in cursor.execute("PRAGMA table_info(promo_codes)").fetchall()
        ]
        if "promo_type" not in promo_columns:
            cursor.execute(
                "ALTER TABLE promo_codes ADD COLUMN promo_type TEXT NOT NULL DEFAULT 'discount'"
            )
        if "bonus_days" not in promo_columns:
            cursor.execute(
                "ALTER TABLE promo_codes ADD COLUMN bonus_days INTEGER DEFAULT 0"
            )
        if "target_tariffs" not in promo_columns:
            cursor.execute("ALTER TABLE promo_codes ADD COLUMN target_tariffs TEXT")
        if "uses_per_user" not in promo_columns:
            cursor.execute(
                "ALTER TABLE promo_codes ADD COLUMN uses_per_user INTEGER DEFAULT 1"
            )
        if "valid_from" not in promo_columns:
            cursor.execute("ALTER TABLE promo_codes ADD COLUMN valid_from TEXT")
        if "expires_at" not in promo_columns:
            cursor.execute("ALTER TABLE promo_codes ADD COLUMN expires_at TEXT")
        if "owner_user_id" not in promo_columns:
            cursor.execute("ALTER TABLE promo_codes ADD COLUMN owner_user_id INTEGER")

        # Add indexes for performance
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_users_telegram_id ON users(telegram_id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_services_user_id ON services(user_id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_payments_user_id ON payments(user_id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_promo_codes_code ON promo_codes(code)"
        )

    logger.info(
        "Database schema has been initialized or updated for advanced promo codes."
    )


# --- User functions ---


def add_user(
    telegram_id: int,
    username: Optional[str],
    full_name: Optional[str],
    referrer_id: Optional[int] = None,
) -> int:
    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO users (telegram_id, username, full_name, registration_date, referrer_id) VALUES (?, ?, ?, ?, ?)",
                (
                    telegram_id,
                    username,
                    full_name,
                    datetime.now().isoformat(),
                    referrer_id,
                ),
            )
            logger.info(f"Added new user with telegram_id {telegram_id}.")
            return cursor.lastrowid
    except sqlite3.IntegrityError:
        logger.warning(f"User with telegram_id {telegram_id} already exists. Ignoring.")
        row = conn.execute(
            "SELECT id FROM users WHERE telegram_id = ?", (telegram_id,)
        ).fetchone()
        return row["id"] if row else None
    except sqlite3.Error as e:
        logger.error(f"Error adding user {telegram_id}: {e}")
        raise


def set_user_had_paid(telegram_id: int) -> None:
    conn = get_db_connection()
    try:
        with conn:
            conn.execute(
                "UPDATE users SET had_paid_subscription = 1 WHERE telegram_id = ?",
                (telegram_id,),
            )
    except sqlite3.Error as e:
        logger.error(f"Error setting paid status for user {telegram_id}: {e}")
        raise


def get_user(telegram_id: int) -> Optional[Dict]:
    conn = get_db_connection()
    try:
        row = conn.execute(
            "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
        ).fetchone()
        return dict(row) if row else None
    except sqlite3.Error as e:
        logger.error(f"Error getting user {telegram_id}: {e}")
        raise


def add_bonus_days_to_user(telegram_id: int, days: int) -> None:
    if days < 0:
        raise ValueError("Bonus days cannot be negative.")
    conn = get_db_connection()
    try:
        with conn:
            conn.execute(
                "UPDATE users SET bonus_days_received = bonus_days_received + ? WHERE telegram_id = ?",
                (days, telegram_id),
            )
    except sqlite3.Error as e:
        logger.error(f"Error adding bonus days to user {telegram_id}: {e}")
        raise


def get_all_users_paginated(
    page: int = 1, per_page: int = 10
) -> Tuple[List[Dict], int]:
    conn = get_db_connection()
    try:
        total = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        offset = (page - 1) * per_page
        users = conn.execute(
            "SELECT * FROM users ORDER BY registration_date DESC LIMIT ? OFFSET ?",
            (per_page, offset),
        ).fetchall()
        total_pages = (total + per_page - 1) // per_page
        return [dict(user) for user in users], total_pages
    except sqlite3.Error as e:
        logger.error(f"Error getting paginated users: {e}")
        raise


def attach_promo_to_user(telegram_id: int, promo_code: str) -> None:
    """Attaches a promo code to the user's profile."""
    conn = get_db_connection()
    try:
        with conn:
            conn.execute(
                "UPDATE users SET attached_promo_code = ? WHERE telegram_id = ?",
                (promo_code.upper(), telegram_id),
            )
        logger.info(f"Attached promo '{promo_code}' to user {telegram_id}.")
    except sqlite3.Error as e:
        logger.error(f"Error attaching promo to user {telegram_id}: {e}")
        raise


def get_attached_promo(telegram_id: int) -> Optional[str]:
    """Returns the user's attached promo code."""
    conn = get_db_connection()
    try:
        result = conn.execute(
            "SELECT attached_promo_code FROM users WHERE telegram_id = ?",
            (telegram_id,),
        ).fetchone()
        return (
            result["attached_promo_code"]
            if result and result["attached_promo_code"]
            else None
        )
    except sqlite3.Error as e:
        logger.error(f"Error getting attached promo for user {telegram_id}: {e}")
        raise


def clear_attached_promo(telegram_id: int) -> None:
    """Clears the user's attached promo code after use."""
    conn = get_db_connection()
    try:
        with conn:
            conn.execute(
                "UPDATE users SET attached_promo_code = NULL WHERE telegram_id = ?",
                (telegram_id,),
            )
        logger.info(f"Cleared attached promo from user {telegram_id}.")
    except sqlite3.Error as e:
        logger.error(f"Error clearing attached promo for user {telegram_id}: {e}")
        raise


# --- Service functions ---


def add_service(
    user_id: int, marzban_username: str, expiry_date: datetime, is_trial: bool = True
) -> None:
    conn = get_db_connection()
    renewal_type = "trial" if is_trial else "paid"
    try:
        with conn:
            conn.execute(
                "INSERT INTO services (user_id, marzban_username, expiry_date, is_trial, is_active, last_renewal_type) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    user_id,
                    marzban_username,
                    expiry_date.isoformat(),
                    is_trial,
                    True,
                    renewal_type,
                ),
            )
    except sqlite3.Error as e:
        logger.error(f"Error adding service for user {user_id}: {e}")
        raise


def get_user_active_service(user_db_id: int) -> Optional[Dict]:
    conn = get_db_connection()
    try:
        return dict(
            conn.execute(
                "SELECT * FROM services WHERE user_id = ? AND is_active = 1",
                (user_db_id,),
            ).fetchone()
        )
    except sqlite3.Error as e:
        logger.error(f"Error getting active service for user {user_db_id}: {e}")
        raise


def get_user_latest_service(user_db_id: int) -> Optional[Dict]:
    conn = get_db_connection()
    try:
        return dict(
            conn.execute(
                "SELECT * FROM services WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                (user_db_id,),
            ).fetchone()
        )
    except sqlite3.Error as e:
        logger.error(f"Error getting latest service for user {user_db_id}: {e}")
        raise


def update_service_expiry(service_id: int, new_expiry_date: datetime) -> None:
    conn = get_db_connection()
    try:
        with conn:
            conn.execute(
                "UPDATE services SET expiry_date = ?, is_active = 1, expiration_notified = 0 WHERE id = ?",
                (new_expiry_date.isoformat(), service_id),
            )
    except sqlite3.Error as e:
        logger.error(f"Error updating service expiry {service_id}: {e}")
        raise


def update_subscription_status(service_id: int, renewal_type: str) -> None:
    conn = get_db_connection()
    try:
        with conn:
            if renewal_type == "paid":
                conn.execute(
                    "UPDATE services SET is_trial = 0, last_renewal_type = ? WHERE id = ?",
                    (renewal_type, service_id),
                )
            else:
                conn.execute(
                    "UPDATE services SET last_renewal_type = ? WHERE id = ?",
                    (renewal_type, service_id),
                )
    except sqlite3.Error as e:
        logger.error(f"Error updating subscription status {service_id}: {e}")
        raise


def deactivate_service(service_id: int) -> None:
    conn = get_db_connection()
    try:
        with conn:
            conn.execute(
                "UPDATE services SET is_active = 0 WHERE id = ?", (service_id,)
            )
    except sqlite3.Error as e:
        logger.error(f"Error deactivating service {service_id}: {e}")
        raise


def get_expired_active_services() -> List[Dict]:
    conn = get_db_connection()
    now_iso = datetime.now().isoformat()
    try:
        results = conn.execute(
            """SELECT s.id as service_id, s.marzban_username, u.telegram_id
               FROM services s JOIN users u ON s.user_id = u.id
               WHERE s.is_active = 1 AND s.expiry_date <= ?""",
            (now_iso,),
        ).fetchall()
        return [dict(row) for row in results]
    except sqlite3.Error as e:
        logger.error(f"Error getting expired active services: {e}")
        raise


def check_trial_eligibility(telegram_id: int) -> bool:
    user = get_user(telegram_id)
    if not user:
        return True  # New user eligible for trial
    return not user["has_received_trial"]


def set_user_trial_received(telegram_id: int) -> None:
    conn = get_db_connection()
    try:
        with conn:
            conn.execute(
                "UPDATE users SET has_received_trial = 1 WHERE telegram_id = ?",
                (telegram_id,),
            )
        logger.info(f"Marked user {telegram_id} as having received trial.")
    except sqlite3.Error as e:
        logger.error(f"Error setting trial received for user {telegram_id}: {e}")
        raise


def get_unnotified_expired_services() -> List[Dict]:
    conn = get_db_connection()
    now_iso = datetime.now().isoformat()
    try:
        results = conn.execute(
            """SELECT s.id as service_id, u.telegram_id
               FROM services s JOIN users u ON s.user_id = u.id
               WHERE s.expiry_date <= ? AND s.is_active = 1 AND s.expiration_notified = 0""",
            (now_iso,),
        ).fetchall()
        return [dict(row) for row in results]
    except sqlite3.Error as e:
        logger.error(f"Error getting unnotified expired services: {e}")
        raise


def mark_expiration_notified(service_id: int) -> None:
    conn = get_db_connection()
    try:
        with conn:
            conn.execute(
                "UPDATE services SET expiration_notified = 1 WHERE id = ?",
                (service_id,),
            )
    except sqlite3.Error as e:
        logger.error(f"Error marking expiration notified for service {service_id}: {e}")
        raise


# --- Payment, stats, and segment functions ---


def log_payment(
    telegram_id: int, username: str, method: str, tariff_desc: str, amount: float
) -> None:
    user = get_user(telegram_id)
    if not user:
        raise ValueError(f"User {telegram_id} not found.")
    conn = get_db_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO payments (user_id, username, payment_method, tariff_description, amount_rub, payment_date) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    user["id"],
                    username,
                    method,
                    tariff_desc,
                    amount,
                    datetime.now().isoformat(),
                ),
            )
    except sqlite3.Error as e:
        logger.error(f"Error logging payment for user {telegram_id}: {e}")
        raise


def get_payment_history(telegram_id: int, limit: int = 5) -> List[Dict]:
    user = get_user(telegram_id)
    if not user:
        return []
    conn = get_db_connection()
    try:
        results = conn.execute(
            "SELECT * FROM payments WHERE user_id = ? ORDER BY payment_date DESC LIMIT ?",
            (user["id"], limit),
        ).fetchall()
        return [dict(row) for row in results]
    except sqlite3.Error as e:
        logger.error(f"Error getting payment history for user {telegram_id}: {e}")
        raise


def get_revenue_between_dates(start: datetime, end: datetime) -> float:
    conn = get_db_connection()
    try:
        res = conn.execute(
            "SELECT SUM(amount_rub) FROM payments WHERE payment_date BETWEEN ? AND ?",
            (start.isoformat(), end.isoformat()),
        ).fetchone()
        return res[0] or 0.0
    except sqlite3.Error as e:
        logger.error(f"Error getting revenue between dates: {e}")
        raise


def get_user_segment(telegram_id: int) -> str:
    db_user = get_user(telegram_id)
    if not db_user:
        return "not_found"
    latest_service = get_user_latest_service(db_user["id"])
    if not latest_service:
        return "new"

    is_expired = datetime.fromisoformat(latest_service["expiry_date"]) <= datetime.now()
    if not is_expired:
        if latest_service["last_renewal_type"] == "paid":
            return "paid"
        if (
            latest_service["last_renewal_type"] == "bonus"
            and db_user["had_paid_subscription"]
        ):
            return "paid_on_bonus"
        return "trial"
    else:
        return "expired_paid" if db_user["had_paid_subscription"] else "expired_trial"


def get_user_ids_by_segment(segment: str) -> List[int]:
    conn = get_db_connection()
    try:
        all_users = conn.execute("SELECT telegram_id FROM users").fetchall()
        if segment == "all":
            return [user["telegram_id"] for user in all_users]
        return [
            user["telegram_id"]
            for user in all_users
            if get_user_segment(user["telegram_id"]) == segment
        ]
    except sqlite3.Error as e:
        logger.error(f"Error getting user IDs by segment {segment}: {e}")
        raise


def get_users_count_by_segment(segment: str) -> int:
    return len(get_user_ids_by_segment(segment))


def get_stats() -> Dict[str, Union[int, float]]:
    conn = get_db_connection()
    try:
        stats = {
            "total_users": conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
            "total_revenue": conn.execute(
                "SELECT SUM(amount_rub) FROM payments"
            ).fetchone()[0]
            or 0.0,
        }

        # Optimized SQL queries for segments
        now_iso = datetime.now().isoformat()

        stats["new"] = conn.execute(
            """SELECT COUNT(u.id) FROM users u
               LEFT JOIN services s ON u.id = s.user_id
               WHERE s.id IS NULL"""
        ).fetchone()[0]

        stats["active_trial"] = conn.execute(
            """SELECT COUNT(DISTINCT u.id) FROM users u
               JOIN services s ON u.id = s.user_id
               WHERE s.expiry_date > ? AND s.last_renewal_type = 'trial' AND s.is_active = 1""",
            (now_iso,),
        ).fetchone()[0]

        stats["active_paid"] = conn.execute(
            """SELECT COUNT(DISTINCT u.id) FROM users u
               JOIN services s ON u.id = s.user_id
               WHERE s.expiry_date > ? AND s.last_renewal_type = 'paid' AND s.is_active = 1""",
            (now_iso,),
        ).fetchone()[0]

        stats["paid_on_bonus"] = conn.execute(
            """SELECT COUNT(DISTINCT u.id) FROM users u
               JOIN services s ON u.id = s.user_id
               WHERE s.expiry_date > ? AND s.last_renewal_type = 'bonus' AND u.had_paid_subscription = 1 AND s.is_active = 1""",
            (now_iso,),
        ).fetchone()[0]

        stats["expired_paid"] = conn.execute(
            """SELECT COUNT(DISTINCT u.id) FROM users u
               JOIN services s ON u.id = s.user_id
               WHERE s.expiry_date <= ? AND u.had_paid_subscription = 1 AND s.is_active = 1""",
            (now_iso,),
        ).fetchone()[0]

        stats["expired_trial"] = conn.execute(
            """SELECT COUNT(DISTINCT u.id) FROM users u
               JOIN services s ON u.id = s.user_id
               WHERE s.expiry_date <= ? AND u.had_paid_subscription = 0 AND s.is_active = 1""",
            (now_iso,),
        ).fetchone()[0]

        return stats
    except sqlite3.Error as e:
        logger.error(f"Error getting stats: {e}")
        raise


# --- Referral functions ---


def get_referral_stats(telegram_id: int) -> Dict[str, int]:
    conn = get_db_connection()
    try:
        count = conn.execute(
            "SELECT COUNT(*) FROM users WHERE referrer_id = ?", (telegram_id,)
        ).fetchone()[0]
        return {"count": count}
    except sqlite3.Error as e:
        logger.error(f"Error getting referral stats for {telegram_id}: {e}")
        raise


def get_top_referrers(limit: int = 10) -> List[Dict]:
    conn = get_db_connection()
    sql = """
        SELECT r.telegram_id, r.username, r.bonus_days_received, COUNT(ref.id) as referral_count,
               IFNULL((SELECT SUM(p.amount_rub) FROM payments p 
                       JOIN users u_ref ON p.user_id = u_ref.id 
                       WHERE u_ref.referrer_id = r.telegram_id), 0) as total_referral_revenue
        FROM users r 
        JOIN users ref ON r.telegram_id = ref.referrer_id
        GROUP BY r.telegram_id 
        ORDER BY total_referral_revenue DESC 
        LIMIT ?
    """
    try:
        results = conn.execute(sql, (limit,)).fetchall()
        return [dict(row) for row in results]
    except sqlite3.Error as e:
        logger.error(f"Error getting top referrers: {e}")
        raise


# --- Promo code functions ---


def validate_promo_code(
    code: str, telegram_id: int, tariff_key: Optional[str] = None
) -> Union[Dict, str]:
    conn = get_db_connection()
    try:
        promo_row = conn.execute(
            "SELECT * FROM promo_codes WHERE upper(code) = ?", (code.upper(),)
        ).fetchone()
        if not promo_row:
            return "Promo code not found."

        promo = dict(promo_row)

        if not promo.get("is_active", 1):
            return "Promo code is inactive."

        now_dt = datetime.now()
        if promo.get("valid_from") and now_dt < datetime.fromisoformat(
            promo["valid_from"]
        ):
            return "This promo code is not yet active."
        if promo.get("expires_at") and now_dt > datetime.fromisoformat(
            promo["expires_at"]
        ):
            return "This promo code has expired."

        if promo["max_uses"] > 0 and promo["current_uses"] >= promo["max_uses"]:
            return "This promo code's usage limit has been reached."

        db_user = get_user(telegram_id)
        if promo["uses_per_user"] > 0 and db_user:
            times_used = conn.execute(
                "SELECT COUNT(*) FROM promo_code_usages WHERE promo_id = ? AND user_id = ?",
                (promo["id"], db_user["id"]),
            ).fetchone()[0]
            if times_used >= promo["uses_per_user"]:
                return (
                    "You have already used this promo code the maximum number of times."
                )

        user_segment = get_user_segment(telegram_id)
        target_segments_str = promo.get("target_segment", "all")
        if target_segments_str != "all":
            allowed_segments = target_segments_str.split(",")
            if user_segment not in allowed_segments:
                return "This promo code is not intended for your user group."

        target_tariffs = promo.get("target_tariffs")
        if tariff_key and target_tariffs and promo["promo_type"] == "discount":
            if tariff_key not in target_tariffs.split(","):
                return "This promo code does not apply to the selected tariff."

        return promo
    except sqlite3.Error as e:
        logger.error(f"Error validating promo code {code}: {e}")
        raise


def increment_promo_code_usage(code: str, telegram_id: int) -> None:
    conn = get_db_connection()
    db_user = get_user(telegram_id)
    promo = conn.execute(
        "SELECT id FROM promo_codes WHERE upper(code) = ?", (code.upper(),)
    ).fetchone()
    if not db_user or not promo:
        return

    try:
        with conn:
            # Update global counter
            conn.execute(
                "UPDATE promo_codes SET current_uses = current_uses + 1 WHERE id = ?",
                (promo["id"],),
            )
            # Record individual usage
            conn.execute(
                "INSERT INTO promo_code_usages (promo_id, user_id) VALUES (?, ?)",
                (promo["id"], db_user["id"]),
            )
    except sqlite3.Error as e:
        logger.error(
            f"Error incrementing promo usage for code {code} by user {telegram_id}: {e}"
        )
        raise


def create_promo_code(data: Dict) -> bool:
    conn = get_db_connection()
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO promo_codes (
                    code, promo_type, discount_percent, bonus_days,
                    target_segment, target_tariffs, max_uses, uses_per_user,
                    valid_from, expires_at, owner_user_id
                ) VALUES (
                    :code, :promo_type, :discount, :bonus_days,
                    :segment, :tariffs, :uses, :uses_per_user,
                    :valid_from, :expires_at, :owner_id
                )""",
                {
                    "code": data["code"].upper(),
                    "promo_type": data["promo_type"],
                    "discount": data.get("discount", 0),
                    "bonus_days": data.get("bonus_days", 0),
                    "segment": data["segment"],
                    "tariffs": data.get("tariffs"),
                    "uses": data["uses"],
                    "uses_per_user": data["uses_per_user"],
                    "valid_from": data.get("valid_from"),
                    "expires_at": data.get("expires_at"),
                    "owner_id": data.get("owner_id"),
                },
            )
        return True
    except sqlite3.IntegrityError:
        return False
    except sqlite3.Error as e:
        logger.error(f"Error creating promo code: {e}")
        raise


def get_all_promo_codes() -> List[Dict]:
    conn = get_db_connection()
    try:
        results = conn.execute(
            "SELECT * FROM promo_codes ORDER BY created_at DESC"
        ).fetchall()
        return [dict(c) for c in results]
    except sqlite3.Error as e:
        logger.error(f"Error getting all promo codes: {e}")
        raise


def delete_promo_code(promo_id: int) -> None:
    conn = get_db_connection()
    try:
        with conn:
            # Explicitly delete usages (backup if CASCADE fails)
            conn.execute(
                "DELETE FROM promo_code_usages WHERE promo_id = ?", (promo_id,)
            )
            # Delete the promo code
            conn.execute("DELETE FROM promo_codes WHERE id = ?", (promo_id,))
        logger.info(f"Promo code ID {promo_id} and its usages deleted.")
    except sqlite3.Error as e:
        logger.error(f"Error deleting promo code {promo_id}: {e}")
        raise


def toggle_promo_code_status(promo_id: int) -> None:
    conn = get_db_connection()
    try:
        with conn:
            conn.execute(
                "UPDATE promo_codes SET is_active = 1 - is_active WHERE id = ?",
                (promo_id,),
            )
    except sqlite3.Error as e:
        logger.error(f"Error toggling promo code status {promo_id}: {e}")
        raise
