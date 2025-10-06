# config.py

# --- Настройки ЮKassa ---
YOOKASSA_SHOP_ID = "1140558"
YOOKASSA_SECRET_KEY = "live_mFEAqj6AVpb9qD4AyXP8z9RBTycJRwyTfEv6zYyVui0"

# --- Telegram ---
# ВАЖНО: Замените на ваш реальный токен
TELEGRAM_BOT_TOKEN = "8057809838:AAFiRDChS0AAJMrvQjqoaNpRSDYAJqDQ8ww"

# --- Роли и Уведомления ---
# ВАЖНО: Укажите ваш юзернейм поддержки
SUPPORT_USERNAME = "@Quazar_manager"
# ВАЖНО: Укажите ID администраторов
ADMIN_IDS = [1724148890, 7584261278]
# ID для получения сервисных уведомлений (например, о проблемах с ключом)
NOTIFICATION_RECIPIENT_IDS = [1724148890]
# ID канала для уведомлений (должен начинаться с -100)
NOTIFICATIONS_CHANNEL_ID = -1002573568558

# --- Подключение к панели Marzban ---
# URL должен быть без /dashboard или /login в конце
MARZBAN_URL = "https://myusavph.sbs"
MARZBAN_USERNAME = "Ivanushka11223"
MARZBAN_PASSWORD = "qweqweqweZ1!"

# --- Оплата ---
# ВАЖНО: Укажите ваши реквизиты
BANK_CARD_NUMBER = "2204 2402 6229 2974"
# ВАЖНО: Укажите ваш токен от CryptoBot
CRYPTO_PAY_TOKEN = "424239:AA3FPjeS4rxQso758ZdLcuBWpcvEN0ZZmRp"
CRYPTO_PAY_ASSETS = ["USDT", "TON", "TRX"]  # Валюты для оплаты

# --- Тарифы ---
# 'id': ('Описание', цена_руб, дни, старая_цена_для_зачеркивания)
TARIFFS = {
    "1m": ("1 месяц", 199, 30, 250),
    "3m": ("3 месяца", 549, 90, 750),
    "6m": ("6 месяцев", 990, 180, 1500),
    "12m": ("1 год", 1899, 365, 2950),
}

# --- Настройки подписок ---
TRIAL_PERIOD_DAYS = 5
# Лимит трафика в ГБ. 0 означает "безлимитный".
DEFAULT_DATA_LIMIT_GB = 0

# --- Название базы данных ---
DB_NAME = "vpn_bot.db"
