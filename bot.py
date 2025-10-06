# bot.py (Настоящая полная версия)

import logging
import qrcode
import io
import asyncio
from datetime import datetime, timedelta

from telegram import (
    Update,
    ReplyKeyboardMarkup,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    CallbackQueryHandler,
    ConversationHandler,
    ContextTypes,
)
from telegram.helpers import escape_markdown
from telegram.error import TelegramError

# Импортируем наши разделенные модули
import config
import database as db
from marzban_api import MarzbanAPI
import crypto_api
import yookassa_api  # <-- ДОБАВЛЕНО

# =================================================================================
# === НАЧАЛО ОСНОВНОГО КОДА БОТА ===
# =================================================================================

# --- Настройка логирования ---
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
    handlers=[
        logging.FileHandler("bot.log", encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger(__name__)

# --- Глобальные переменные и константы ---
MARZBAN_CLIENT: MarzbanAPI | None = None
(
    PROFILE_PHOTO_PATH,
    WELCOME_PHOTO_PATH,
    SUPPORT_PHOTO_PATH,
    ACTIVE_SUB_PHOTO_PATH,
    DIS_SUB_PHOTO_PATH,
) = (
    "QUAZARvpn.jpg",
    "Welcome.jpg",
    "Support.jpg",
    "Active_sub.jpg",
    "Dis_sub.png",
)

PROMO_TEXT = """
🚀 **Добро пожаловать в QuazarVPN!**

Наш сервис обеспечивает быстрый и безопасный доступ в интернет без ограничений.

💻 **Работает везде:**
Один ключ подходит для всех ваших устройств:
- Смартфоны (Android, iOS)
- Компьютеры (Windows, macOS, Linux)
- Планшеты и телевизоры (Android TV)

✅ **Тест на 5 дней бесплатно!**
Нажмите кнопку «🔑 Получить бесплатно», чтобы моментально получить пробный ключ и оценить стабильность и скорость нашего сервиса.
"""

GET_TRIAL_MARKUP = ReplyKeyboardMarkup(
    [["🔑 Получить бесплатно"]], resize_keyboard=True
)
MAIN_MENU_MARKUP = ReplyKeyboardMarkup(
    [
        ["👤 Профиль", "🔑 Моя подписка"],
        ["🎁 Бонусы"],
        ["💳 Продлить подписку"],
        ["❓ Поддержка"],
    ],
    resize_keyboard=True,
)
ADMIN_MENU_MARKUP = ReplyKeyboardMarkup(
    [
        ["📊 Статистика", "💰 Доходы"],
        ["🏆 Топ рефоводов", "👤 Найти пользователя"],
        ["👥 Список всех", "📢 Рассылки и Акции"],
        ["⚙️ Промокоды", "⬅️ Выход из админки"],
    ],
    resize_keyboard=True,
)

# Состояния для диалогов (ДОБАВЛЕНО НОВОЕ СОСТОЯНИЕ)
(
    AWAIT_ID_INPUT,
    SHOW_USER_LIST,
    MANAGE_USER_MENU,
    AWAIT_MANUAL_ACTION,
    AWAIT_MANUAL_DAYS,
    SELECT_TARIFF,
    AWAIT_CUSTOM_MONTHS,
    AWAIT_CUSTOM_CONFIRM,
    SELECT_PAYMENT_METHOD,
    AWAIT_MANUAL_PAID,
    SELECT_ASSET,
    AWAIT_PAYMENT_CHECK,
    AWAIT_CUSTOM_ADMIN_MONTHS,
    SELECT_SEGMENT,
    SELECT_ACTION,
    AWAIT_MESSAGE_TEXT,
    CONFIRM_ACTION,
    AWAIT_DAYS_TO_ADD,
    SELECT_REVENUE_PERIOD,
    AWAIT_CUSTOM_DATE_RANGE,
    PROMO_MENU,
    PROMO_AWAIT_CODE,
    PROMO_AWAIT_TYPE,
    PROMO_AWAIT_VALUE,
    PROMO_AWAIT_SEGMENT,
    PROMO_AWAIT_TARIFFS,
    PROMO_AWAIT_USES,
    PROMO_AWAIT_USES_PER_USER,
    PROMO_AWAIT_EXPIRY,
    PROMO_AWAIT_CONFIRMATION,
    AWAIT_PROMO_CODE_INPUT,
    AWAIT_ADMIN_PROMO_SELECTION,
    AWAIT_YOOKASSA_CHECK,  # <-- ДОБАВЛЕНО
) = range(
    33
)  # <-- УВЕЛИЧЕНО


# =================================================================================
# === БЛОК ОПРЕДЕЛЕНИЯ ВСЕХ ФУНКЦИЙ-ОБРАБОТЧИКОВ И ПОМОЩНИКОВ ===
# =================================================================================


# --- Background Jobs ---
async def show_revenue_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    keyboard = [
        [InlineKeyboardButton("За сегодня", callback_data="rev_period:0")],
        [InlineKeyboardButton("За вчера", callback_data="rev_period:1")],
        [InlineKeyboardButton("За 7 дней", callback_data="rev_period:7")],
        [InlineKeyboardButton("За 30 дней", callback_data="rev_period:30")],
        [
            InlineKeyboardButton(
                "Выбрать свой период", callback_data="rev_period:custom"
            )
        ],
        [InlineKeyboardButton("❌ Закрыть", callback_data="rev_period:cancel")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    text = "Выберите период для отчета по доходам:"
    if update.callback_query:
        await update.callback_query.edit_message_text(text, reply_markup=reply_markup)
    else:
        await update.message.reply_text(text, reply_markup=reply_markup)
    return SELECT_REVENUE_PERIOD


async def process_revenue_period_choice(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    query = update.callback_query
    await query.answer()
    choice = query.data.split(":")[1]
    if choice == "cancel":
        await query.edit_message_text("Действие отменено.")
        return ConversationHandler.END
    if choice == "custom":
        await query.edit_message_text(
            "Введите диапазон дат в формате `ДД.ММ.ГГГГ-ДД.ММ.ГГГГ`\n"
            "Например: `01.06.2024-30.06.2024`"
        )
        return AWAIT_CUSTOM_DATE_RANGE
    now = datetime.now()
    start_of_today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end_date = now
    days = int(choice)
    period_text = ""
    if days == 0:
        start_date = start_of_today
        period_text = "сегодня"
    elif days == 1:
        start_date = start_of_today - timedelta(days=1)
        end_date = start_of_today - timedelta(microseconds=1)
        period_text = "вчера"
    elif days == 7:
        start_date = start_of_today - timedelta(days=6)
        period_text = "последние 7 дней"
    elif days == 30:
        start_date = start_of_today - timedelta(days=29)
        period_text = "последние 30 дней"
    else:
        await query.edit_message_text("Неизвестный период.")
        return ConversationHandler.END
    revenue = db.get_revenue_between_dates(start_date, end_date)
    await query.edit_message_text(
        f"💰 Доход за {period_text}: **{revenue:.2f} RUB**",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton("⬅️ Назад", callback_data="rev_period:back")]]
        ),
    )
    return SELECT_REVENUE_PERIOD


async def process_custom_date_range(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    date_range_str = update.message.text
    try:
        start_date_str, end_date_str = date_range_str.split("-")
        start_date = datetime.strptime(start_date_str.strip(), "%d.%m.%Y")
        end_date = datetime.strptime(end_date_str.strip(), "%d.%m.%Y").replace(
            hour=23, minute=59, second=59
        )
        if start_date > end_date:
            await update.message.reply_text(
                "❌ Ошибка: Начальная дата не может быть позже конечной."
            )
            return AWAIT_CUSTOM_DATE_RANGE
        revenue = db.get_revenue_between_dates(start_date, end_date)
        await update.message.reply_text(
            f"💰 Доход за период с {start_date_str} по {end_date_str}: **{revenue:.2f} RUB**",
            parse_mode="Markdown",
        )
        return ConversationHandler.END
    except (ValueError, IndexError):
        await update.message.reply_text(
            "❌ Неверный формат. Пожалуйста, введите даты в формате `ДД.ММ.ГГГГ-ДД.ММ.ГГГГ`."
        )
        return AWAIT_CUSTOM_DATE_RANGE


async def check_expired_users(context: ContextTypes.DEFAULT_TYPE):
    logger.info("Running job: Checking for expired users...")
    expired_services = db.get_expired_active_services()
    if not expired_services:
        logger.info("Job finished: No expired users found.")
        return

    for service in expired_services:
        service_id, marzban_username, telegram_id = (
            service["service_id"],
            service["marzban_username"],
            service["telegram_id"],
        )
        logger.info(
            f"Processing expired service {service_id} (Marzban User: {marzban_username}) for user {telegram_id}"
        )

        if MARZBAN_CLIENT.modify_user(marzban_username, status="disabled"):
            logger.info(f"Successfully disabled user {marzban_username} in Marzban.")
            db.deactivate_service(service_id)
            message = (
                "👀 **Вас снова начнут ограничивать.**.\n\n"
                "⏸️**Не позволяйте блокировкам решать, что вам смотреть. Верните себе контроль.**.\n\n"
                "🆘 Нужна помощь? Мы на связи 24/7, чтобы вы не остались наедине с проблемой."
            )
            keyboard = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "💳 Продлить подписку", callback_data="start_renewal"
                        )
                    ]
                ]
            )
            await send_notification(context, telegram_id, message, keyboard=keyboard)
        else:
            logger.error(f"Failed to disable user {marzban_username} in Marzban.")
        await asyncio.sleep(0.5)


# --- Core Helper Functions ---
def is_admin(user_id: int) -> bool:
    return user_id in config.ADMIN_IDS


def _get_instructions_menu(back_callback_data: str) -> tuple[str, InlineKeyboardMarkup]:
    caption = "Выберите вашу операционную систему для получения подробной инструкции:"
    keyboard = [
        [
            InlineKeyboardButton(
                "📱 Android", url="https://teletype.in/@quazarvpnbot/QuazarANDROID"
            )
        ],
        [
            InlineKeyboardButton(
                "📱 iPhone (iOS)", url="https://teletype.in/@quazarvpnbot/QuazarIOS"
            )
        ],
        [
            InlineKeyboardButton(
                "💻 Windows", url="https://teletype.in/@quazarvpnbot/QuazarWindows"
            )
        ],
        [
            InlineKeyboardButton(
                "💻 macOS", url="https://teletype.in/@quazarvpnbot/QuazarMacOS"
            )
        ],
        [
            InlineKeyboardButton(
                "📺 AndroidTV(TV)",
                url="https://teletype.in/@quazarvpnbot/QuazarVPNAndroidTV",
            )
        ],
        [InlineKeyboardButton("⬅️ Назад", callback_data=back_callback_data)],
    ]
    return caption, InlineKeyboardMarkup(keyboard)


async def show_instructions_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query = update.callback_query
    await query.answer()
    origin = query.data.split(":")[1]
    if origin == "from_subscription":
        back_callback = "show_subscription_from_profile"
    elif origin == "from_support":
        back_callback = "show_support_menu"
    else:
        logger.warning(f"Неизвестный источник для инструкций: {origin}")
        await query.edit_message_text("Произошла ошибка. Пожалуйста, начните сначала.")
        return
    caption, reply_markup = _get_instructions_menu(back_callback_data=back_callback)
    try:
        if query.message.photo:
            await query.edit_message_caption(
                caption=caption, reply_markup=reply_markup, parse_mode="Markdown"
            )
        else:
            await query.edit_message_text(
                text=caption, reply_markup=reply_markup, parse_mode="Markdown"
            )
    except TelegramError as e:
        logger.warning(
            f"Не удалось отредактировать сообщение с фото: {e}. Редактирую как текст."
        )
        try:
            await query.edit_message_text(
                text=caption, reply_markup=reply_markup, parse_mode="Markdown"
            )
        except TelegramError as inner_e:
            logger.error(
                f"Не удалось отредактировать сообщение с инструкциями: {inner_e}"
            )


async def send_notification(
    context: ContextTypes.DEFAULT_TYPE,
    user_id: int,
    message: str,
    keyboard: InlineKeyboardMarkup | ReplyKeyboardMarkup = None,
):
    try:
        await context.bot.send_message(
            chat_id=user_id, text=message, parse_mode="Markdown", reply_markup=keyboard
        )
        return True
    except TelegramError as e:
        logger.error(f"Failed to send notification to {user_id}: {e}")
        return False


async def grant_subscription(
    context: ContextTypes.DEFAULT_TYPE,
    user_id_to_grant: int,  # ЭТО Telegram ID пользователя
    days_to_add: int,
    renewal_type: str = "bonus",
) -> bool:
    """
    Ключевая функция для выдачи/продления подписки.
    Создает/обновляет пользователя в Marzban и синхронизирует локальную БД.
    """
    logger.info(
        f"Granting subscription for user {user_id_to_grant}: {days_to_add} days, type: {renewal_type}"
    )

    # 1. Получаем пользователя из нашей БД
    user_to_grant = db.get_user(user_id_to_grant)
    if not user_to_grant:
        logger.error(
            f"grant_subscription: User with ID {user_id_to_grant} not found in DB."
        )
        return False

    marzban_username = f"tg_{user_id_to_grant}"

    # 2. Работаем с Marzban
    marzban_user = MARZBAN_CLIENT.get_user(marzban_username)

    # Определяем новую дату истечения
    if marzban_user and marzban_user.get("expire") and marzban_user.get("expire") > 0:
        current_expiry_ts = marzban_user.get("expire", 0)
        current_expiry_dt = datetime.fromtimestamp(current_expiry_ts)
        start_date = max(datetime.now(), current_expiry_dt)
    else:
        start_date = datetime.now()

    new_expiry_date = start_date + timedelta(days=abs(days_to_add))

    if days_to_add < 0:
        if not (marzban_user and marzban_user.get("expire")):
            logger.warning(
                f"Cannot shorten subscription for {marzban_username} as they have no active sub."
            )
            return False
        new_expiry_date = start_date + timedelta(days=days_to_add)

    # Если пользователя нет в Marzban, создаем его
    if not marzban_user:
        if days_to_add <= 0:
            return False

        logger.info(f"User {marzban_username} not found in Marzban. Creating...")
        add_result = MARZBAN_CLIENT.add_user(
            username=marzban_username,
            expire_days=days_to_add,
            data_limit_gb=config.DEFAULT_DATA_LIMIT_GB,
        )
        if not add_result:
            logger.error(f"Failed to CREATE user {marzban_username} in Marzban.")
            return False
    else:
        # Если пользователь есть, обновляем его
        if not MARZBAN_CLIENT.modify_user(
            username=marzban_username, expire=new_expiry_date, status="active"
        ):
            logger.error(f"Failed to MODIFY user {marzban_username} in Marzban.")
            return False

    logger.info(
        f"User {marzban_username} in Marzban is now active until: {new_expiry_date}"
    )

    # 3. Синхронизируем нашу локальную БД
    # Здесь user_to_grant["id"] - это ID из внутренней БД users.id, не Telegram ID
    service_in_db = db.get_user_latest_service(user_to_grant["id"])
    if service_in_db:
        logger.info(f"Updating existing service ID {service_in_db['id']} in local DB.")
        db.update_service_expiry(service_in_db["id"], new_expiry_date)
        db.update_subscription_status(service_in_db["id"], renewal_type)
    else:
        logger.info(f"Creating new service in local DB for user {user_id_to_grant}.")
        db.add_service(
            user_id=user_to_grant[
                "id"
            ],  # user_to_grant["id"] это id из вашей БД, не Telegram ID
            marzban_username=marzban_username,
            expiry_date=new_expiry_date,
            is_trial=(renewal_type == "trial"),
        )

    # --- ДОБАВЛЕНА СТРОКА: Отмечаем, что пользователь получил триал ---
    if renewal_type == "trial":
        db.set_user_trial_received(
            user_id_to_grant
        )  # user_id_to_grant здесь это Telegram ID

    logger.info(f"Subscription grant for {user_id_to_grant} completed successfully.")
    return True


async def show_qr_code(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    try:
        marzban_username = query.data.split(":")[1]
    except IndexError:
        await query.message.reply_text(
            "❌ Ошибка: не удалось получить данные для QR-кода."
        )
        return

    marzban_user_data = MARZBAN_CLIENT.get_user(marzban_username)
    if not marzban_user_data or not marzban_user_data.get("subscription_url"):
        await query.message.reply_text(
            "❌ Ошибка генерации QR-кода (не удалось получить ссылку из панели)."
        )
        return

    subscription_url = marzban_user_data["subscription_url"]

    try:
        await query.message.delete()
    except TelegramError:
        pass

    qr_img = qrcode.make(subscription_url)
    bio = io.BytesIO()
    bio.name = "qr.png"
    qr_img.save(bio, "PNG")
    bio.seek(0)

    keyboard = [
        [
            InlineKeyboardButton(
                "⬅️ Назад", callback_data="show_subscription_from_profile"
            )
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.message.reply_photo(
        photo=bio,
        caption="Сканируйте этот QR-код в вашем VPN-приложении для автоматической настройки.",
        reply_markup=reply_markup,
    )


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Exception while handling an update:", exc_info=context.error)


def calculate_custom_tariff(months: int) -> dict:
    sorted_tariffs_by_month = sorted(
        [(round(v[2] / 30), v) for k, v in config.TARIFFS.items()],
        key=lambda item: item[0],
        reverse=True,
    )
    one_month_price = config.TARIFFS["1m"][1]
    total_price, total_days, remaining_months = 0, 0, months
    while remaining_months > 0:
        found_package = False
        for tariff_months, (_, price, days, _) in sorted_tariffs_by_month:
            if tariff_months > 0 and remaining_months >= tariff_months:
                num_packages = remaining_months // tariff_months
                total_price += price * num_packages
                total_days += days * num_packages
                remaining_months -= tariff_months * num_packages
                found_package = True
                break
        if not found_package:
            total_price += one_month_price
            total_days += 30
            remaining_months -= 1
    naive_price = months * one_month_price
    savings = naive_price - total_price if naive_price > total_price else 0
    return {
        "desc": f"Своя подписка ({months} мес.)",
        "price": total_price,
        "days": total_days,
        "months": months,
        "savings": savings,
    }


async def process_successful_payment(
    context: ContextTypes.DEFAULT_TYPE,
    user_data: dict,
    user_id: int,
    tariff_key: str,
    method: str,
    custom_months: int = 0,
    override_price: float = None,
):
    # 'applied_promo' может быть установлен как пользователем, так и админом
    applied_promo = user_data.get("applied_promo")
    user = db.get_user(user_id)
    if not user:
        logger.error(f"process_successful_payment: User with ID {user_id} not found.")
        return

    if applied_promo:
        # Инкрементируем счетчик и открепляем промокод от пользователя
        db.increment_promo_code_usage(applied_promo["code"], user_id)
        db.clear_attached_promo(user_id)  # Очищаем прикрепленный промокод
        logger.info(
            f"Processed and cleared promo '{applied_promo['code']}' for user {user_id}."
        )

    service_before_grant = db.get_user_active_service(user["id"])
    if tariff_key == "custom" and custom_months > 0:
        custom_tariff = calculate_custom_tariff(custom_months)
        desc, original_price, days_to_add = (
            custom_tariff.get("desc"),
            custom_tariff.get("price", 0),
            custom_tariff.get("days", 0),
        )
    elif tariff_key == "custom":  # Для случая, когда custom_tariff уже в user_data
        custom_tariff = user_data.get("custom_tariff", {})
        desc, original_price, days_to_add = (
            custom_tariff.get("desc"),
            custom_tariff.get("price"),
            custom_tariff.get("days"),
        )
    else:
        desc, original_price, days_to_add, _ = config.TARIFFS.get(
            tariff_key, ("Неизвестно", 0, 0, 0)
        )

    # Определяем финальную цену: либо переданную явно (для админа), либо со скидкой, либо полную
    final_price = (
        override_price
        if override_price is not None
        else (
            round(original_price * (1 - applied_promo["discount_percent"] / 100))
            if applied_promo
            else original_price
        )
    )

    db.log_payment(user_id, user["username"], method, desc, final_price)
    db.set_user_had_paid(user_id)
    await grant_subscription(context, user_id, days_to_add, renewal_type="paid")
    if referrer_id := user["referrer_id"]:
        bonus_days = int(days_to_add * 0.2)
        final_bonus = min(bonus_days, 50)
        if final_bonus > 0 and await grant_subscription(
            context, referrer_id, final_bonus, renewal_type="bonus"
        ):
            db.add_bonus_days_to_user(referrer_id, final_bonus)
            await send_notification(
                context,
                referrer_id,
                f"🎉 Ваш друг продлил подписку! Вам начислено *{final_bonus}* бонусных дней.",
            )
    op_text = "продлена" if service_before_grant else "создана"
    message_to_user = f"✅ Ваша подписка была успешно {op_text} на *{days_to_add}* дн.!"
    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "🔑 Показать мою подписку",
                    callback_data="show_subscription_from_profile",
                )
            ]
        ]
    )
    await send_notification(context, user_id, message_to_user, keyboard=keyboard)
    # Очищаем временные данные сессии, включая применённый промокод
    user_data.pop("applied_promo", None)
    user_data.pop("selected_tariff", None)
    user_data.pop("custom_tariff", None)
    user_data.pop("invoice_id", None)
    user_data.pop("yookassa_payment_id", None)  # Очищаем и ID платежа ЮKassa


async def show_renewal_options(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = update.effective_user.id

    # --- НОВАЯ ЛОГИКА: Проверяем прикрепленный промокод в начале процесса оплаты ---
    attached_promo_code_text = db.get_attached_promo(user_id)
    context.user_data.pop(
        "applied_promo", None
    )  # Сбрасываем предыдущий промокод из сессии

    if attached_promo_code_text:
        # Валидируем его (вдруг истек или неактивен, или не для текущего сегмента)
        promo_data = db.validate_promo_code(attached_promo_code_text, user_id, None)
        if isinstance(promo_data, dict) and promo_data.get("promo_type") == "discount":
            # Если промокод валидный и на скидку, сохраняем его в сессию для этого процесса оплаты
            context.user_data["applied_promo"] = promo_data
            logger.info(
                f"Auto-applied promo '{attached_promo_code_text}' for user {user_id} for this session."
            )
        else:
            # Если промокод невалидный или не скидочный, открепляем его от пользователя
            db.clear_attached_promo(user_id)
            logger.warning(
                f"Cleared invalid attached promo '{attached_promo_code_text}' from user {user_id}: {promo_data}."
            )

    # --- КОНЕЦ НОВОЙ ЛОГИКИ ---

    text = "🔥 **Распродажа!**\n\nВыберите готовый тариф по специальной цене или соберите свой собственный:"
    keyboard = []
    sorted_tariffs = sorted(config.TARIFFS.items(), key=lambda item: item[1][2])
    for k, (desc, price, _, old_price) in sorted_tariffs:
        button_text = f"{desc} — {price} ₽"
        if old_price and old_price > price:
            discount = round(((old_price - price) / old_price) * 100)
            button_text = (
                f"🔥 {desc} — {price} ₽ (Скидка {discount}%)"
                if k == "12m"
                else f"{desc} — {price} ₽ (Скидка {discount}%)"
            )
        keyboard.append(
            [InlineKeyboardButton(button_text, callback_data=f"select_tariff:{k}")]
        )
    keyboard.append(
        [
            InlineKeyboardButton(
                "🗓 Собрать свою подписку", callback_data="select_tariff:custom"
            )
        ]
    )
    reply_markup = InlineKeyboardMarkup(keyboard)

    target_message = update.message if not query else query.message
    try:
        await target_message.delete()
    except Exception:
        pass

    await context.bot.send_message(
        chat_id=target_message.chat_id,
        text=text,
        reply_markup=reply_markup,
        parse_mode="Markdown",
    )

    return SELECT_TARIFF


async def select_tariff_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    tariff_key = query.data.split(":")[1]

    # --- НОВАЯ ЛОГИКА: Проверяем, подходит ли прикрепленный промокод для этого тарифа ---
    if applied_promo := context.user_data.get("applied_promo"):
        promo_validation_result = db.validate_promo_code(
            applied_promo["code"], update.effective_user.id, tariff_key
        )
        if isinstance(promo_validation_result, str):
            # Если промокод не подходит для этого тарифа, сообщаем об этом
            await query.answer(promo_validation_result, show_alert=True)
            # И удаляем его из текущей сессии оплаты, чтобы не было скидки
            del context.user_data["applied_promo"]
            logger.info(
                f"Promo '{applied_promo['code']}' is not valid for tariff '{tariff_key}'. Removed from session."
            )
    # --- КОНЕЦ НОВОЙ ЛОГИКИ ---

    if tariff_key == "custom":
        await query.edit_message_text(
            "Введите желаемое количество месяцев (например: 5, 8, 14).\n\nМинимум - 2, максимум - 24 месяца."
        )
        return AWAIT_CUSTOM_MONTHS
    else:
        context.user_data["selected_tariff"] = tariff_key
        await show_payment_method_selection(update, context)
        return SELECT_PAYMENT_METHOD


async def process_custom_tariff_months(
    update: Update, context: ContextTypes.DEFAULT_TYPE
):
    try:
        months = int(update.message.text)
        if not 2 <= months <= 24:
            raise ValueError("Invalid month range")
    except (ValueError, TypeError):
        await update.message.reply_text(
            "❌ Пожалуйста, введите целое число от 2 до 24."
        )
        return AWAIT_CUSTOM_MONTHS
    custom_tariff = calculate_custom_tariff(months)
    context.user_data["custom_tariff"] = custom_tariff
    text = f"**📊 Ваш расчет для {months} месяцев:**\n\nИтоговая стоимость: **{custom_tariff['price']} ₽**\nСрок подписки: **~{months} мес. ({custom_tariff['days']} дней)**"
    if custom_tariff["savings"] > 0:
        text += f"\n\n✅ Ваша экономия: **{custom_tariff['savings']} ₽** по сравнению с покупкой помесячно!"
    text += "\n\nВсе верно?"
    keyboard = [
        [
            InlineKeyboardButton(
                "✅ Да, перейти к оплате", callback_data="custom_confirm"
            )
        ],
        [
            InlineKeyboardButton(
                "❌ Нет, выбрать другой тариф", callback_data="back_to_tariffs"
            )
        ],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        text, reply_markup=reply_markup, parse_mode="Markdown"
    )
    return AWAIT_CUSTOM_CONFIRM


async def confirm_custom_tariff_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
):
    context.user_data["selected_tariff"] = "custom"
    await show_payment_method_selection(update, context)
    return SELECT_PAYMENT_METHOD


async def show_payment_method_selection(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    chat_id_override: int | None = None,
):
    query = update.callback_query
    chat_id = chat_id_override or (
        query.message.chat_id if query else update.effective_chat.id
    )
    if not chat_id:
        logger.error("show_payment_method_selection: could not determine chat_id")
        return ConversationHandler.END

    applied_promo = context.user_data.get("applied_promo")
    message_text = "Отлично! Теперь выберите удобный способ оплаты:"

    tariff_key = context.user_data.get("selected_tariff")
    original_price = 0

    if tariff_key == "custom":
        original_price = context.user_data.get("custom_tariff", {}).get("price", 0)
        tariff_desc = context.user_data.get("custom_tariff", {}).get(
            "desc", "Кастомный тариф"
        )
    else:
        tariff_info = config.TARIFFS.get(tariff_key)
        if tariff_info:
            tariff_desc, original_price = tariff_info[0], tariff_info[1]
        else:
            tariff_desc = "Неизвестный тариф"

    if applied_promo:
        new_price = round(
            original_price * (1 - applied_promo["discount_percent"] / 100)
        )
        message_text = (
            f"**Вы выбрали тариф:** «{tariff_desc}»\n"
            f"✅ Промокод `{applied_promo['code']}` успешно применен! Ваша скидка: {applied_promo['discount_percent']}%\n"
            f"Новая стоимость: **{new_price} ₽** (вместо {original_price} ₽)\n\n"
            "Выберите удобный способ оплаты:"
        )
    else:
        message_text = (
            f"**Вы выбрали тариф:** «{tariff_desc}»\n"
            f"**К оплате:** {original_price} ₽\n\n"
            "Выберите удобный способ оплаты:"
        )

    # ИЗМЕНЕНИЕ: Добавляем кнопку ЮKassa
    keyboard_list = [
        [
            InlineKeyboardButton(
                "💳 Банковская карта (РФ) / СБП", callback_data="pay_method_yookassa"
            )
        ],
        [
            InlineKeyboardButton(
                "🤖 Оплата криптовалютой", callback_data="pay_method_crypto"
            )
        ],
    ]

    keyboard_list.append(
        [InlineKeyboardButton("⬅️ Назад к тарифам", callback_data="back_to_tariffs")]
    )

    keyboard = InlineKeyboardMarkup(keyboard_list)

    target_message = query.message if query else update.message
    try:
        await target_message.edit_text(
            text=message_text, reply_markup=keyboard, parse_mode="Markdown"
        )
    except Exception:
        if query:
            await query.message.delete()
        await context.bot.send_message(
            chat_id=chat_id,
            text=message_text,
            reply_markup=keyboard,
            parse_mode="Markdown",
        )

    return SELECT_PAYMENT_METHOD


async def cancel_payment_flow(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """
    Отменяет процесс оплаты, но СНАЧАЛА проверяет, не был ли он уже оплачен.
    """
    if query := update.callback_query:
        await query.answer("Проверяем и отменяем...", show_alert=False)

    # --- ЗАЩИТА ОТ ОПЛАЧЕННОЙ ОТМЕНЫ ДЛЯ ЮKassa ---
    if yookassa_payment_id := context.user_data.get("yookassa_payment_id"):
        logger.info(
            f"Final check for YooKassa payment {yookassa_payment_id} before cancellation."
        )
        payment_info = yookassa_api.get_payment_status(yookassa_payment_id)

        if payment_info and payment_info.status == "succeeded":
            logger.warning(
                f"YooKassa payment {yookassa_payment_id} was paid just before cancellation. Processing payment."
            )

            # Если пользователь успел оплатить и нажать "отмена", мы должны обработать платеж
            await query.edit_message_text(
                "✅ Оплата прошла! Продлеваю вашу подписку..."
            )

            tariff_key = context.user_data.get("selected_tariff")
            custom_months = context.user_data.get("custom_tariff", {}).get("months", 0)
            user_id = update.effective_user.id

            await process_successful_payment(
                context,
                context.user_data,
                user_id,
                tariff_key,
                "yookassa_on_cancel",  # Указываем специальный метод для логов
                custom_months=custom_months,
                override_price=float(payment_info.amount.value),
            )
            return ConversationHandler.END  # Завершаем диалог, не отменяя его

    # --- ЗАЩИТА ОТ ОПЛАЧЕННОЙ ОТМЕНЫ ДЛЯ КРИПТЫ (у вас уже есть, но проверим) ---
    if invoice_id := context.user_data.get("invoice_id"):
        logger.info(f"Final check for invoice {invoice_id} before cancellation.")
        invoices = crypto_api.get_invoices(invoice_ids=str(invoice_id))
        if invoices and invoices[0] and invoices[0].get("status") == "paid":
            logger.warning(
                f"Invoice {invoice_id} was paid just before cancellation. Processing payment."
            )
            await query.edit_message_text(
                "✅ Оплата прошла! Продлеваю вашу подписку..."
            )
            tariff_key = context.user_data.get("selected_tariff")
            custom_months = context.user_data.get("custom_tariff", {}).get("months", 0)
            user_id = update.effective_user.id
            await process_successful_payment(
                context,
                context.user_data,
                user_id,
                tariff_key,
                "crypto_on_cancel",
                custom_months=custom_months,
            )
            return ConversationHandler.END

    # --- ЕСЛИ ПЛАТЕЖИ НЕ БЫЛИ ОПЛАЧЕНЫ - запускается логика отмены ---

    # 1. Отменяем фоновую задачу (если она есть)
    if yookassa_payment_id := context.user_data.get("yookassa_payment_id"):
        job_name = f"yookassa_check_{yookassa_payment_id}"
        current_jobs = context.job_queue.get_jobs_by_name(job_name)
        if current_jobs:
            for job in current_jobs:
                job.schedule_removal()
            logger.info(f"Cancelled yookassa auto-check job: {job_name}")

    if invoice_id := context.user_data.get("invoice_id"):
        job_name = f"check_{invoice_id}"
        current_jobs = context.job_queue.get_jobs_by_name(job_name)
        if current_jobs:
            for job in current_jobs:
                job.schedule_removal()
            logger.info(f"Cancelled crypto auto-check job: {job_name}")
        crypto_api.delete_invoice(invoice_id)  # Для крипты еще удаляем счет

    # 2. Сообщаем пользователю и очищаем сессию
    if query:
        try:
            await query.edit_message_text(
                "Действие отменено. Счет на оплату был удален/отменен."
            )
        except TelegramError as e:
            logger.warning(f"Error editing message on cancel: {e}")
    else:
        await update.message.reply_text(
            "Действие отменено.", reply_markup=MAIN_MENU_MARKUP
        )

    # Очищаем все возможные ключи из сессии
    keys_to_clear = [
        "applied_promo",
        "selected_tariff",
        "custom_tariff",
        "invoice_id",
        "payment_message_id",
        "yookassa_payment_id",
        "yookassa_message_id",
    ]
    for key in keys_to_clear:
        if key in context.user_data:
            del context.user_data[key]

    return ConversationHandler.END


# --- НОВЫЕ ФУНКЦИИ-ОБРАБОТЧИКИ ДЛЯ ЮKassa ---
async def yookassa_payment_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """
    Создает счет в ЮKassa, отправляет пользователю ссылку и запускает автопроверку.
    (Обновленная версия с измененным текстом и копируемой ссылкой)
    """
    query = update.callback_query
    await query.answer()

    tariff_key = context.user_data.get("selected_tariff")
    if not tariff_key:
        await query.edit_message_text("❌ Сессия истекла. Пожалуйста, начните заново.")
        return ConversationHandler.END

    if tariff_key == "custom":
        custom_tariff = context.user_data.get("custom_tariff", {})
        desc, price = custom_tariff.get("desc"), custom_tariff.get("price")
        custom_months = custom_tariff.get("months", 0)
    else:
        desc, price, _, _ = config.TARIFFS[tariff_key]
        custom_months = 0

    if applied_promo := context.user_data.get("applied_promo"):
        final_price = round(price * (1 - applied_promo["discount_percent"] / 100))
    else:
        final_price = price

    await query.edit_message_text("⏳ Создаю безопасную ссылку для оплаты...")

    payment_object = yookassa_api.create_payment(
        amount=final_price,
        description=desc,
        return_url=f"https://t.me/{context.bot.username}",
        metadata={"user_id": str(update.effective_user.id)},
    )

    if payment_object and payment_object.id:
        context.user_data["yookassa_payment_id"] = payment_object.id

        # --- НАЧАЛО ИЗМЕНЕНИЙ В СООБЩЕНИИ ---
        payment_url = payment_object.confirmation.confirmation_url

        keyboard = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("✅ Перейти к оплате", url=payment_url)],
                [
                    InlineKeyboardButton(
                        "🔄 Я оплатил / Проверить",
                        callback_data="check_yookassa_payment",
                    )
                ],
                [InlineKeyboardButton("❌ Отмена", callback_data="cancel_invoice")],
            ]
        )

        # Новый, улучшенный текст сообщения
        message_text = (
            f"**🧾 Ваш счет готов**\n\n"
            f"**К оплате:** `{final_price} RUB` за «{escape_markdown(desc)}»\n\n"
            f"1. Для оплаты нажмите на кнопку **«Перейти к оплате»**.\n"
            f"2. Если кнопка не работает или вы хотите оплатить с другого устройства (например, с компьютера), "
            f"скопируйте ссылку ниже и вставьте ее в браузер:\n\n"
            f"`{escape_markdown(payment_url)}`\n\n"
            f"После успешной оплаты вернитесь в бот. Мы проверим платеж автоматически в течение минуты."
        )

        sent_message = await query.edit_message_text(
            message_text, reply_markup=keyboard, parse_mode="Markdown"
        )
        # --- КОНЕЦ ИЗМЕНЕНИЙ В СООБЩЕНИИ ---

        if sent_message:
            context.user_data["yookassa_message_id"] = sent_message.message_id

        context.job_queue.run_once(
            auto_check_yookassa_payment,
            when=timedelta(seconds=60),
            chat_id=query.message.chat_id,
            user_id=query.message.chat_id,
            name=f"yookassa_check_{payment_object.id}",
            data={
                "payment_id": payment_object.id,
                "attempt": 1,
                "chat_id": query.message.chat_id,
                "tariff_key": tariff_key,
                "custom_months": custom_months,
                "user_data_snapshot": context.user_data.copy(),
            },
        )
        return AWAIT_YOOKASSA_CHECK
    else:
        await query.edit_message_text(
            "❌ Произошла ошибка при создании счета. Пожалуйста, попробуйте другой способ оплаты."
        )
        return SELECT_PAYMENT_METHOD


async def check_yookassa_payment_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """
    Проверяет статус платежа в ЮKassa по кнопке от пользователя.
    """
    query = update.callback_query
    await query.answer("Проверяю статус платежа...")

    payment_id = context.user_data.get("yookassa_payment_id")
    if not payment_id:
        await query.edit_message_text("❌ Сессия проверки истекла.")
        return ConversationHandler.END

    # Используем наш API-модуль для получения статуса
    payment_info = yookassa_api.get_payment_status(payment_id)

    if payment_info and payment_info.status == "succeeded":
        await query.edit_message_text("✅ Оплата прошла! Продлеваю вашу подписку...")

        # Получаем данные для вызова главной функции обработки платежа
        tariff_key = context.user_data.get("selected_tariff")
        custom_months = context.user_data.get("custom_tariff", {}).get("months", 0)

        await process_successful_payment(
            context,
            context.user_data,
            update.effective_user.id,
            tariff_key,
            "yookassa",  # Метод оплаты
            custom_months=custom_months,
            override_price=float(payment_info.amount.value),
        )
        # Очищаем сессию и завершаем диалог
        context.user_data.pop("yookassa_payment_id", None)
        return ConversationHandler.END

    elif payment_info and payment_info.status == "pending":
        await context.bot.send_message(
            query.effective_chat.id,
            "⏳ **Ожидаем подтверждения...**\n\nПлатеж еще не поступил. Наша система проверяет его автоматически, но вы можете нажать кнопку еще раз через минуту.",
        )
        # Остаемся в том же состоянии, чтобы пользователь мог нажать кнопку снова
        return AWAIT_YOOKASSA_CHECK

    else:  # Платеж отменен, истек или не найден
        await query.edit_message_text(
            "❌ **Платеж не найден или был отменен.**\n\nУбедитесь, что вы завершили оплату. Если проблема не решится, обратитесь в поддержку.",
        )
        context.user_data.pop("yookassa_payment_id", None)
        # Завершаем диалог, так как текущий платеж недействителен
        return ConversationHandler.END


async def yookassa_payment_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """
    Создает счет в ЮKassa, отправляет пользователю ссылку и запускает автопроверку.
    (Финальная версия с кнопкой Поддержки)
    """
    query = update.callback_query
    await query.answer()

    tariff_key = context.user_data.get("selected_tariff")
    if not tariff_key:
        await query.edit_message_text("❌ Сессия истекла. Пожалуйста, начните заново.")
        return ConversationHandler.END

    if tariff_key == "custom":
        custom_tariff = context.user_data.get("custom_tariff", {})
        desc, price = custom_tariff.get("desc"), custom_tariff.get("price")
        custom_months = custom_tariff.get("months", 0)
    else:
        desc, price, _, _ = config.TARIFFS[tariff_key]
        custom_months = 0

    if applied_promo := context.user_data.get("applied_promo"):
        final_price = round(price * (1 - applied_promo["discount_percent"] / 100))
    else:
        final_price = price

    await query.edit_message_text("⏳ Создаю безопасную ссылку для оплаты...")

    payment_object = yookassa_api.create_payment(
        amount=final_price,
        description=desc,
        return_url=f"https://t.me/{context.bot.username}",
        metadata={"user_id": str(update.effective_user.id)},
    )

    if payment_object and payment_object.id:
        context.user_data["yookassa_payment_id"] = payment_object.id

        payment_url = payment_object.confirmation.confirmation_url

        # --- НАЧАЛО ИЗМЕНЕНИЙ В КЛАВИАТУРЕ ---
        keyboard = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("✅ Перейти к оплате", url=payment_url)],
                [
                    InlineKeyboardButton(
                        "🔄 Я оплатил / Проверить",
                        callback_data="check_yookassa_payment",
                    )
                ],
                [
                    InlineKeyboardButton("❌ Отмена", callback_data="cancel_invoice"),
                    # <-- НОВАЯ КНОПКА ПОДДЕРЖКИ -->
                    InlineKeyboardButton(
                        "🆘 Поддержка",
                        url=f"https://t.me/{config.SUPPORT_USERNAME.lstrip('@')}",
                    ),
                ],
            ]
        )
        # --- КОНЕЦ ИЗМЕНЕНИЙ В КЛАВИАТУРЕ ---

        # Новый, улучшенный текст сообщения
        message_text = (
            f"**🧾 Ваш счет готов**\n\n"
            f"**К оплате:** `{final_price} RUB` за «{escape_markdown(desc)}»\n\n"
            f"1. Для оплаты нажмите на кнопку **«Перейти к оплате»**.\n"
            f"2. Если кнопка не работает, скопируйте ссылку ниже и вставьте ее в браузер:\n"
            f"`{escape_markdown(payment_url)}`\n\n"
            f"Если возникли любые проблемы с оплатой, нажмите **«Поддержка»**."
        )

        sent_message = await query.edit_message_text(
            message_text, reply_markup=keyboard, parse_mode="Markdown"
        )

        if sent_message:
            context.user_data["yookassa_message_id"] = sent_message.message_id

        # Запускаем фоновую задачу (без изменений)
        context.job_queue.run_once(
            auto_check_yookassa_payment,
            when=timedelta(seconds=60),
            chat_id=query.message.chat_id,
            user_id=query.message.chat_id,
            name=f"yookassa_check_{payment_object.id}",
            data={
                "payment_id": payment_object.id,
                "attempt": 1,
                "chat_id": query.message.chat_id,
                "tariff_key": tariff_key,
                "custom_months": custom_months,
                "user_data_snapshot": context.user_data.copy(),
            },
        )
        return AWAIT_YOOKASSA_CHECK
    else:
        await query.edit_message_text(
            "❌ Произошла ошибка при создании счета. Пожалуйста, попробуйте другой способ оплаты."
        )
        return SELECT_PAYMENT_METHOD


async def manual_payment_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    tariff_key = context.user_data.get("selected_tariff")

    if not tariff_key:
        await query.edit_message_text("❌ Сессия истекла.")
        return ConversationHandler.END

    if tariff_key == "custom":
        custom_tariff_data = context.user_data.get("custom_tariff", {})
        desc = custom_tariff_data.get("desc", "Кастомный тариф")
        price = custom_tariff_data.get("price", 0)
    else:
        desc, price, _, _ = config.TARIFFS.get(tariff_key, ("Неизвестно", 0, 0, 0))

    applied_promo = context.user_data.get("applied_promo")
    if applied_promo:
        final_price = round(price * (1 - applied_promo["discount_percent"] / 100))
        final_price_str = f"**{final_price}** руб. (вместо {price} руб.)"
    else:
        final_price_str = f"`{price}` руб."

    text = (
        f"**🧾 Счет на оплату (перевод)**\n\n"
        f"**Тариф:** {desc}\n"
        f"**К оплате:** {final_price_str}\n\n"
        f"**Реквизиты для перевода (СБП/Озон Банк):**\n👉 `{config.BANK_CARD_NUMBER}`\n\n"
        f"**Важно:** После перевода обязательно нажмите кнопку «✅ Я оплатил» ниже.\n\n"
        f"💡Для перевода без комиссии, можно использовать Тинькофф банк. Для перевода через СБП можно обратиться к нашему саппорту."
    )

    keyboard = [
        [InlineKeyboardButton("✅ Я оплатил", callback_data="manual_paid")],
        [
            InlineKeyboardButton(
                "🆘 Помощь с оплатой",
                url=f"https://t.me/{config.SUPPORT_USERNAME.lstrip('@')}",
            )
        ],
        [
            InlineKeyboardButton(
                "⬅️ Назад к выбору оплаты", callback_data="back_to_payment_methods"
            )
        ],
    ]
    await query.edit_message_text(
        text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown"
    )
    return AWAIT_MANUAL_PAID


async def manual_paid_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    text = "✅ **Заявка принята!**\n\nТеперь, пожалуйста, напишите нашему менеджеру для подтверждения платежа. Он уже ждёт вашего сообщения. 👇"
    keyboard = [
        [
            InlineKeyboardButton(
                "👨‍💻 Связаться с менеджером",
                url=f"https://t.me/{config.SUPPORT_USERNAME.lstrip('@')}",
            )
        ],
        [InlineKeyboardButton("⬅️ Назад", callback_data="back_to_payment_methods")],
    ]
    await query.edit_message_text(
        text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown"
    )
    return AWAIT_MANUAL_PAID


async def show_asset_selection_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
):
    query = update.callback_query
    await query.answer()
    if invoice_id := context.user_data.get("invoice_id"):
        job_name = f"check_{invoice_id}"
        current_jobs = context.job_queue.get_jobs_by_name(job_name)
        if current_jobs:
            for job in current_jobs:
                job.schedule_removal()
        logger.info(
            f"User wants to change currency. Final check for invoice {invoice_id}."
        )
        invoices = crypto_api.get_invoices(invoice_ids=str(invoice_id))
        if invoices and invoices[0] and invoices[0].get("status") == "paid":
            logger.warning(
                f"Invoice {invoice_id} was paid before changing currency. Processing payment."
            )
            await query.edit_message_text(
                "✅ Оплата уже прошла! Продлеваю вашу подписку..."
            )
            tariff_key = context.user_data.get("selected_tariff")
            custom_months = (
                context.user_data.get("custom_tariff", {}).get("months", 0)
                if tariff_key == "custom"
                else 0
            )
            user_id = update.effective_user.id
            await process_successful_payment(
                context,
                context.user_data,
                user_id,
                tariff_key,
                "crypto",
                custom_months=custom_months,
            )
            return ConversationHandler.END
        crypto_api.delete_invoice(invoice_id)
        logger.info(f"Changing currency: Deleted unpaid invoice {invoice_id}.")
    keyboard_assets = [
        InlineKeyboardButton(asset, callback_data=f"select_asset:{asset}")
        for asset in config.CRYPTO_PAY_ASSETS
    ]
    keyboard = [keyboard_assets[i : i + 3] for i in range(0, len(keyboard_assets), 3)]
    keyboard.append(
        [
            InlineKeyboardButton(
                "⬅️ Назад к выбору оплаты", callback_data="back_to_payment_methods"
            )
        ]
    )
    await query.edit_message_text(
        "👇 Выберите удобную криптовалюту для оплаты:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
    return SELECT_ASSET


async def select_asset_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    asset = query.data.split(":")[1]
    user_id = query.from_user.id
    tariff_key = context.user_data.get("selected_tariff")
    if not tariff_key:
        await query.edit_message_text(
            "❌ Ваша сессия истекла. Пожалуйста, начните заново.", reply_markup=None
        )
        return ConversationHandler.END
    desc, price_rub = (
        (
            context.user_data.get("custom_tariff", {}).get("desc"),
            context.user_data.get("custom_tariff", {}).get("price"),
        )
        if tariff_key == "custom"
        else (config.TARIFFS.get(tariff_key)[0], config.TARIFFS.get(tariff_key)[1])
    )
    if applied_promo := context.user_data.get("applied_promo"):
        price_rub = round(price_rub * (1 - applied_promo["discount_percent"] / 100))
    await query.edit_message_text(f"⏳ Считаю курс для {asset}...")
    rate = crypto_api.get_exchange_rate(asset, "RUB")
    if not rate:
        await query.edit_message_text(
            "❌ **Не удалось получить курс валюты.**\n\nПожалуйста, попробуйте еще раз через минуту или выберите другую валюту."
        )
        return SELECT_ASSET
    final_amount = price_rub / rate
    payload_data = f"{user_id}:{tariff_key}" + (
        f":{context.user_data.get('custom_tariff', {}).get('months', 0)}"
        if tariff_key == "custom"
        else ""
    )
    invoice = crypto_api.create_invoice(final_amount, asset, payload_data)
    if not invoice:
        await query.edit_message_text(
            "❌ **Не удалось создать счет.**\n\nЧто-то пошло не так. Попробуйте выбрать другую валюту или способ оплаты."
        )
        return SELECT_ASSET
    context.user_data["invoice_id"] = invoice["invoice_id"]
    amount_str = f"{final_amount:.8f}".rstrip("0").rstrip(".")
    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    f"✅ Оплатить {amount_str} {asset}", url=invoice["pay_url"]
                )
            ],
            [
                InlineKeyboardButton(
                    "🔄 Проверить оплату", callback_data="check_payment"
                )
            ],
            [
                InlineKeyboardButton(
                    "⬅️ Другая валюта", callback_data="change_currency"
                ),
                InlineKeyboardButton("❌ Отмена", callback_data="cancel_invoice"),
            ],
        ]
    )
    sent_message = await query.edit_message_text(
        text=(
            f"**🧾 Ваш счет в криптовалюте:**\n\n"
            f"**Тариф:** «{escape_markdown(desc)}»\n"
            f"**Сумма к оплате:** `{amount_str} {asset}`\n\n"
            "Нажмите на кнопку ниже для оплаты. После перевода вернитесь и нажмите «Проверить оплату».\n\n"
            "_Мы будем автоматически проверять платеж в течение 20 минут._"
        ),
        reply_markup=keyboard,
        parse_mode="Markdown",
    )
    if sent_message:
        context.user_data["payment_message_id"] = sent_message.message_id
    custom_months = (
        context.user_data.get("custom_tariff", {}).get("months", 0)
        if tariff_key == "custom"
        else 0
    )
    context.job_queue.run_once(
        auto_check_payment,
        when=timedelta(seconds=60),
        chat_id=query.message.chat_id,
        user_id=query.message.chat_id,
        name=f"check_{invoice['invoice_id']}",
        data={
            "invoice_id": invoice["invoice_id"],
            "attempt": 1,
            "chat_id": query.message.chat_id,
            "tariff_key": tariff_key,
            "custom_months": custom_months,
            "user_data_snapshot": context.user_data.copy(),
        },
    )
    return AWAIT_PAYMENT_CHECK


async def auto_check_yookassa_payment(context: ContextTypes.DEFAULT_TYPE):
    """
    Автоматически проверяет статус платежа ЮKassa в фоновом режиме.
    Полный аналог auto_check_payment для крипты.
    """
    job_data = context.job.data
    payment_id, chat_id, attempt = (
        job_data.get("payment_id"),
        job_data.get("chat_id"),
        job_data.get("attempt", 1),
    )
    if not all([payment_id, chat_id]):
        logger.error(f"Авто-проверка ЮKassa запущена с неполными данными: {job_data}")
        return

    # Защита от старых задач: если пользователь начал новый платеж, старая задача не должна вмешиваться
    current_user_data = context.application.user_data.get(chat_id, {})
    if current_user_data.get("yookassa_payment_id") != payment_id:
        logger.info(
            f"Авто-проверка для платежа ЮKassa {payment_id} остановлена, он больше не актуален для пользователя {chat_id}."
        )
        return

    logger.info(f"Автопроверка платежа ЮKassa {payment_id}, попытка {attempt}")

    payment_info = yookassa_api.get_payment_status(payment_id)

    if payment_info and payment_info.status == "succeeded":
        logger.info(
            f"Платеж ЮKassa {payment_id} оплачен (автопроверка). Продлеваем подписку..."
        )

        # Используем снимок данных, который мы сохранили при создании задачи
        snapshot_user_data = job_data.get("user_data_snapshot", {})
        tariff_key = job_data.get("tariff_key")
        custom_months = job_data.get("custom_months")

        await process_successful_payment(
            context,
            snapshot_user_data,
            chat_id,  # user_id из chat_id
            tariff_key,
            "yookassa_auto",
            custom_months=custom_months,
            override_price=float(payment_info.amount.value),
        )

        # Попытаемся убрать кнопки у сообщения, если оно еще существует
        try:
            if message_id_to_edit := snapshot_user_data.get("yookassa_message_id"):
                await context.bot.edit_message_reply_markup(
                    chat_id=chat_id, message_id=message_id_to_edit, reply_markup=None
                )
        except TelegramError as e:
            logger.warning(
                f"Не удалось убрать кнопки у сообщения об оплате ЮKassa после авто-проверки: {e}"
            )

        if chat_id in context.application.user_data:
            context.application.user_data[chat_id].clear()  # Очищаем сессию
        return

    # Если не оплачен и попытки не закончились, планируем следующую проверку
    if attempt < 20:  # Проверяем ~20 минут
        job_data["attempt"] += 1
        context.job_queue.run_once(
            auto_check_yookassa_payment,
            when=timedelta(seconds=60),
            chat_id=chat_id,
            user_id=chat_id,  # user_id здесь это chat_id
            name=f"yookassa_check_{payment_id}",
            data=job_data,
        )
    else:
        logger.info(f"Проверка платежа ЮKassa {payment_id} завершена по таймауту.")


async def auto_check_payment(context: ContextTypes.DEFAULT_TYPE):
    job_data = context.job.data
    invoice_id, chat_id, attempt = (
        job_data.get("invoice_id"),
        job_data.get("chat_id"),
        job_data.get("attempt", 1),
    )
    if not all([invoice_id, chat_id]):
        logger.error(f"Auto-check job запущен с неполными данными: {job_data}")
        return
    current_user_data = context.application.user_data.get(chat_id, {})
    if current_user_data.get("invoice_id") != invoice_id:
        logger.info(
            f"Auto-check для инвойса {invoice_id} остановлен, так как он больше не актуален для пользователя {chat_id}."
        )
        return
    logger.info(f"Автопроверка платежа для инвойса {invoice_id}, попытка {attempt}")
    invoices = crypto_api.get_invoices(invoice_ids=str(invoice_id))
    if invoices and invoices[0] and invoices[0].get("status") == "paid":
        logger.info(
            f"Инвойс {invoice_id} оплачен (автопроверка). Пытаемся продлить подписку..."
        )
        snapshot_user_data = job_data.get("user_data_snapshot", {})
        payload_parts = invoices[0]["payload"].split(":")
        user_id_from_payload = int(payload_parts[0])
        tariff_key = job_data.get("tariff_key")
        custom_months = job_data.get("custom_months")
        await process_successful_payment(
            context,
            snapshot_user_data,
            user_id_from_payload,
            tariff_key,
            "crypto_auto",
            custom_months=custom_months,
        )
        try:
            if message_id_to_edit := snapshot_user_data.get("payment_message_id"):
                await context.bot.edit_message_reply_markup(
                    chat_id=chat_id, message_id=message_id_to_edit, reply_markup=None
                )
        except TelegramError as e:
            logger.warning(
                f"Не удалось убрать кнопки у сообщения об оплате после авто-проверки: {e}"
            )
        if chat_id in context.application.user_data:
            context.application.user_data[chat_id].clear()
        return
    if attempt < 20:
        job_data["attempt"] += 1
        context.job_queue.run_once(
            auto_check_payment,
            when=timedelta(seconds=60),
            chat_id=chat_id,
            user_id=chat_id,
            name=f"check_{invoice_id}",
            data=job_data,
        )
    else:
        logger.info(f"Проверка инвойса {invoice_id} завершена по таймауту.")


async def check_payment_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not context.user_data.get("invoice_id"):
        await query.answer("Этот счет уже был обработан.", show_alert=True)
        try:
            await query.edit_message_reply_markup(reply_markup=None)
        except TelegramError:
            pass
        return ConversationHandler.END
    await query.answer("Проверяю статус платежа...")
    invoice_id = context.user_data.get("invoice_id")
    if not invoice_id:
        await query.edit_message_text("❌ Сессия проверки истекла.")
        return ConversationHandler.END
    invoices = crypto_api.get_invoices(invoice_ids=str(invoice_id))
    if invoices and invoices[0]["status"] == "paid":
        await query.edit_message_text("✅ Оплата прошла! Продлеваю вашу подписку...")
        payload_parts = invoices[0]["payload"].split(":")
        user_id_from_payload, tariff_key, custom_months_str = (
            int(payload_parts[0]),
            payload_parts[1],
            payload_parts[2] if len(payload_parts) > 2 else "0",
        )
        custom_months = int(custom_months_str) if custom_months_str else 0

        await process_successful_payment(
            context,
            context.user_data,
            user_id_from_payload,
            tariff_key,
            "crypto_manual",
            custom_months=custom_months,
        )
        return ConversationHandler.END
    else:
        await context.bot.send_message(
            query.effective_chat.id,
            "⏳ **Ожидаем подтверждения...**\n\nПлатеж еще не поступил. Обычно это занимает несколько минут.\n\nМожете нажать «Проверить оплату» еще раз через пару минут.",
        )
        return AWAIT_PAYMENT_CHECK


async def key_not_working_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    keyboard = [
        [
            InlineKeyboardButton(
                "✅ Да, сообщить о проблеме", callback_data="confirm_report_issue"
            )
        ],
        [
            InlineKeyboardButton(
                "❌ Нет, это случайность", callback_data="cancel_report_issue"
            )
        ],
    ]
    caption = "Вы уверены, что ваш ключ не работает?\n\nЭто действие отправит уведомление администратору для оказания помощи."
    await query.message.delete()
    try:
        with open(SUPPORT_PHOTO_PATH, "rb") as photo:
            await query.message.reply_photo(
                photo=photo,
                caption=caption,
                reply_markup=InlineKeyboardMarkup(keyboard),
            )
    except FileNotFoundError:
        logger.warning(
            f"Файл {SUPPORT_PHOTO_PATH} не найден. Отправляется только текст."
        )
        await query.message.reply_text(
            caption, reply_markup=InlineKeyboardMarkup(keyboard)
        )


async def confirm_report_issue_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query = update.callback_query
    await query.answer()
    user = update.effective_user
    admin_message = (
        f"⚠️ **Проблема с ключом!** ⚠️\n\n"
        f"Пользователь **{escape_markdown(user.full_name)}** сообщил о проблеме.\n\n"
        f"**ID:** `{user.id}`\n"
        f"**Username:** @{user.username if user.username else 'N/A'}\n\n"
        f"Пожалуйста, свяжитесь с ним."
    )
    notification_destinations = []

    if config.NOTIFICATION_RECIPIENT_IDS:
        notification_destinations.extend(config.NOTIFICATION_RECIPIENT_IDS)
    if config.NOTIFICATIONS_CHANNEL_ID:
        notification_destinations.append(config.NOTIFICATIONS_CHANNEL_ID)

    for chat_id in set(notification_destinations):
        try:
            await context.bot.send_message(
                chat_id=chat_id, text=admin_message, parse_mode="Markdown"
            )
        except Exception as e:
            logger.error(
                f"Не удалось отправить уведомление о проблеме в чат {chat_id}: {e}"
            )

    support_username_for_url = config.SUPPORT_USERNAME.lstrip("@")
    displayed_support_username = config.SUPPORT_USERNAME

    final_text = (
        f"✅ **Заявка принята!**\n\n"
        f"Наша команда поддержки уже получила ваше сообщение.\n"
        f"Ожидайте ответа в ближайшее время — мы обязательно поможем!\n\n"
        f"📬 Связаться напрямую: [{escape_markdown(displayed_support_username)}](https://t.me/{support_username_for_url})"
    )

    try:
        if query.message.photo:
            await query.edit_message_caption(
                caption=final_text, parse_mode="Markdown", reply_markup=None
            )
        elif query.message.text:
            await query.edit_message_text(
                text=final_text, parse_mode="Markdown", reply_markup=None
            )
    except TelegramError as e:
        logger.warning(f"Could not edit message on issue report confirmation: {e}")


async def cancel_report_issue_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
):
    query = update.callback_query
    await query.answer()
    await query.message.delete()
    await show_subscription(update, context)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    ref_id = (
        int(context.args[0].replace("ref_", ""))
        if context.args and context.args[0].startswith("ref_")
        else None
    )
    if not db.get_user(user.id):
        db.add_user(user.id, user.username, user.full_name, ref_id)
        try:
            with open(WELCOME_PHOTO_PATH, "rb") as photo:
                await update.message.reply_photo(
                    photo=photo,
                    caption=PROMO_TEXT,
                    parse_mode="Markdown",
                    reply_markup=GET_TRIAL_MARKUP,
                )
        except FileNotFoundError:
            logger.warning(
                f"Файл {WELCOME_PHOTO_PATH} не найден. Отправляется только текст."
            )
            await update.message.reply_text(
                PROMO_TEXT, reply_markup=GET_TRIAL_MARKUP, parse_mode="Markdown"
            )
    else:
        await update.message.reply_text(
            f"С возвращением, {user.full_name}! 👋", reply_markup=MAIN_MENU_MARKUP
        )


async def get_free_trial(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    is_eligible_for_trial = db.check_trial_eligibility(user.id)
    if not is_eligible_for_trial:
        logger.info(f"Пользователь {user.id} уже получал триал по кнопке. Отказ.")
        text = (
            "Похоже, вы уже использовали свой бесплатный пробный ключ. Его можно получить только один раз.\n\n"
            "Вы можете приобрести новую подписку или проверить бонусы."
        )
        keyboard = [
            [
                InlineKeyboardButton(
                    "🎁 Бонусы", callback_data="show_bonus_menu_from_profile"
                ),
                InlineKeyboardButton(
                    "💳 Продлить подписку", callback_data="start_renewal"
                ),
            ]
        ]
        await update.message.reply_text(
            text, reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return
    logger.info(f"Пользователь {user.id} получает триальный ключ впервые.")
    if not db.get_user(user.id):
        db.add_user(user.id, user.username, user.full_name)
    await update.message.reply_text(
        "🎉 Отлично! Создаю ваш личный ключ...", reply_markup=MAIN_MENU_MARKUP
    )
    db_user = db.get_user(user.id)
    if not db_user:
        logger.error(
            f"Не удалось получить данные пользователя {user.id} после создания."
        )
        await update.message.reply_text(
            "❌ Произошла внутренняя ошибка. Попробуйте позже."
        )
        return
    if await grant_subscription(
        context, user.id, config.TRIAL_PERIOD_DAYS, renewal_type="trial"
    ):
        if referrer_id := db_user["referrer_id"]:
            bonus_days = 5
            if await grant_subscription(
                context, referrer_id, bonus_days, renewal_type="bonus"
            ):
                db.add_bonus_days_to_user(referrer_id, bonus_days)
                await send_notification(
                    context,
                    referrer_id,
                    f"🎉 По вашей ссылке зарегистрировался новый пользователь! Мы начислили вам *{bonus_days}* бонусных дней.",
                )
        await show_subscription(update, context)
    else:
        await update.message.reply_text(
            "❌ **Ошибка при создании ключа.**\n\nПожалуйста, попробуйте еще раз через минуту или обратитесь в поддержку."
        )


async def handle_unexpected_messages(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    user_id = update.effective_user.id
    active_dialog_keys = [
        "selected_tariff",
        "mass_action_segment",
        "managed_user_id",
        "new_promo",
        "admin_confirm_flow",
    ]
    if any(key in context.user_data for key in active_dialog_keys):
        return
    db_user = db.get_user(user_id)
    if db_user and db.get_user_latest_service(db_user["id"]):
        return
    await update.message.reply_text(
        "Пожалуйста, нажмите кнопку «🔑 Получить бесплатно» ниже, чтобы начать.",
        reply_markup=GET_TRIAL_MARKUP,
    )


async def notify_expired_users(context: ContextTypes.DEFAULT_TYPE):
    logger.info("Running job: Checking for users to notify about expiration...")
    users_to_notify = db.get_unnotified_expired_services()
    if not users_to_notify:
        logger.info("Job finished: No new expired users to notify.")
        return
    for service in users_to_notify:
        service_id, telegram_id = service["service_id"], service["telegram_id"]
        logger.info(f"Notifying user {telegram_id} about expired service {service_id}")
        message = (
            "⌛️ **Срок действия вашей подписки истек**.\n\n"
            "Ваш ключ будет деактивирован в течение часа. "
            "Чтобы продолжить пользоваться сервисом без перерыва, пожалуйста, продлите подписку."
        )
        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "💳 Продлить подписку", callback_data="start_renewal"
                    )
                ]
            ]
        )
        if await send_notification(context, telegram_id, message, keyboard=keyboard):
            db.mark_expiration_notified(service_id)
        await asyncio.sleep(0.5)


async def show_profile(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    db_user = db.get_user(user.id)
    if not db_user:
        await update.message.reply_text(
            "😕 Кажется, произошел сбой. Давайте начнем сначала!"
        )
        await start(update, context)
        return

    service = db.get_user_active_service(db_user["id"])
    safe_full_name = escape_markdown(user.full_name or "Пользователь")
    safe_username = (
        f"@{escape_markdown(user.username)}" if user.username else "не указан"
    )
    user_info = f"👤 **Ваш профиль**\n\n▫️ **Имя:** {safe_full_name}\n▫️ **Username:** {safe_username}\n▫️ **Telegram ID:** `{user.id}`\n\n"

    attached_promo = db.get_attached_promo(user.id)
    if attached_promo:
        user_info += f"🎟️ **Прикреплен промокод:** `{attached_promo}`\n_Скидка применится при следующей оплате._\n\n"

    if service:
        expiry_date_str = datetime.fromisoformat(service["expiry_date"]).strftime(
            "%d.%m.%Y"
        )
        user_info += f"🔑 **Статус подписки:**\nАктивна до **{expiry_date_str}**"
        keyboard = [
            [
                InlineKeyboardButton(
                    "🔑 Показать мою подписку",
                    callback_data="show_subscription_from_profile",
                )
            ]
        ]
        keyboard.append(
            [
                InlineKeyboardButton(
                    "🎟️ Активировать промокод", callback_data="enter_promo_start"
                )
            ]
        )
        photo_path = PROFILE_PHOTO_PATH
    else:
        user_info += "🔑 **Статус подписки:**\nНе активна."
        keyboard = [
            [
                InlineKeyboardButton(
                    "🎁 Бонусы", callback_data="show_bonus_menu_from_profile"
                ),
                InlineKeyboardButton(
                    "💳 Продлить подписку", callback_data="start_renewal"
                ),
            ]
        ]
        photo_path = DIS_SUB_PHOTO_PATH

    reply_markup = InlineKeyboardMarkup(keyboard)
    try:
        with open(photo_path, "rb") as photo:
            await update.message.reply_photo(
                photo=photo,
                caption=user_info,
                parse_mode="Markdown",
                reply_markup=reply_markup,
            )
    except FileNotFoundError:
        logger.warning(f"Файл {photo_path} не найден. Отправляется только текст.")
        await update.message.reply_text(
            user_info, parse_mode="Markdown", reply_markup=reply_markup
        )


async def show_subscription(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    user = update.effective_user
    chat_id = update.effective_chat.id

    if query:
        await query.answer()
        if query.message:
            try:
                await query.message.delete()
            except TelegramError as e:
                logger.warning(f"Could not delete message in show_subscription: {e}")
    elif update.message:
        pass

    db_user = db.get_user(user.id)
    if not db_user:
        await context.bot.send_message(
            chat_id, "😕 Кажется, вы у нас впервые. Давайте начнем!"
        )
        await start(update, context)
        return

    marzban_username = f"tg_{user.id}"
    logger.info(f"Fetching subscription status for {marzban_username} from Marzban...")
    marzban_user_data = MARZBAN_CLIENT.get_user(marzban_username)

    is_active_in_marzban = (
        marzban_user_data
        and marzban_user_data.get("status") == "active"
        and marzban_user_data.get("expire", 0) > datetime.now().timestamp()
    )

    photo_path, caption, keyboard = None, "", []

    if is_active_in_marzban:
        subscription_url = marzban_user_data.get("subscription_url")
        expiry_date = datetime.fromtimestamp(marzban_user_data.get("expire", 0))

        service_in_db = db.get_user_latest_service(db_user["id"])
        if service_in_db:
            db.get_db_connection().execute(
                "UPDATE services SET expiry_date = ?, is_active = 1 WHERE id = ?",
                (expiry_date.isoformat(), service_in_db["id"]),
            ).connection.commit()
        else:
            db.add_service(db_user["id"], marzban_username, expiry_date, is_trial=False)

        if not subscription_url:
            caption = "✅ Ваша подписка активна, но не удалось получить ссылку. Пожалуйста, обратитесь в поддержку."
            keyboard = [
                [
                    InlineKeyboardButton(
                        "❓ Поддержка",
                        url=f"https://t.me/{config.SUPPORT_USERNAME.lstrip('@')}",
                    )
                ]
            ]
            photo_path = ACTIVE_SUB_PHOTO_PATH
        else:
            caption = (
                f"✅ **Ваша подписка активна!**\n\n"
                f"▫️ **Действует до:** {expiry_date.strftime('%d.%m.%Y %H:%M')}\n\n"
                f"👇 **Ваша ссылка-подписка:**\n`{subscription_url}`"
            )
            keyboard = [
                [
                    InlineKeyboardButton(
                        "📱 Показать QR-код",
                        callback_data=f"show_qr:{marzban_username}",
                    ),
                    InlineKeyboardButton(
                        "📚 Инструкции",
                        callback_data="show_instructions:from_subscription",
                    ),
                ],
                [
                    InlineKeyboardButton("💳 Продлить", callback_data="start_renewal"),
                    InlineKeyboardButton(
                        "🆘 Проблема с ключом", callback_data="key_not_working"
                    ),
                ],
            ]
            photo_path = ACTIVE_SUB_PHOTO_PATH
    else:
        service_in_db = db.get_user_active_service(db_user["id"])
        if service_in_db:
            db.deactivate_service(service_in_db["id"])

        caption = "🔑 **Ваша подписка не активна**\n\nЧтобы продолжить пользоваться сервисом, вы можете получить бонусы или продлить подписку."
        keyboard = [
            [
                InlineKeyboardButton(
                    "🎁 Бонусы", callback_data="show_bonus_menu_from_profile"
                ),
                InlineKeyboardButton(
                    "💳 Продлить подписку", callback_data="start_renewal"
                ),
            ]
        ]
        photo_path = DIS_SUB_PHOTO_PATH

    try:
        with open(photo_path, "rb") as photo:
            await context.bot.send_photo(
                chat_id=chat_id,
                photo=photo,
                caption=caption,
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup(keyboard),
            )
    except (FileNotFoundError, TypeError):
        logger.warning(
            f"Photo {photo_path} not found or path is None. Sending text only."
        )
        await context.bot.send_message(
            chat_id=chat_id,
            text=caption,
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )


async def show_support(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    target_chat_id = update.effective_chat.id
    if query:
        await query.answer()
        await query.message.delete()
    caption = (
        "**❓ Центр поддержки**\n\n"
        "Не получается подключиться или есть вопросы по оплате? Мы поможем!\n\n"
        "1️⃣ **Инструкции:**\n"
        "Сначала загляните в наши подробные гайды с картинками. "
        "Скорее всего, ответ уже там.\n\n"
        "2️⃣ **Связаться с нами:**\n"
        "Если инструкции не помогли, смело пишите нашему менеджеру."
    )
    keyboard = [
        [
            InlineKeyboardButton(
                "📚 Инструкции по настройке",
                callback_data="show_instructions:from_support",
            )
        ],
        [
            InlineKeyboardButton(
                f"👨‍💻 Связаться с менеджером",
                url=f"https://t.me/{config.SUPPORT_USERNAME.lstrip('@')}",
            )
        ],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    try:
        with open(SUPPORT_PHOTO_PATH, "rb") as photo:
            await context.bot.send_photo(
                chat_id=target_chat_id,
                photo=photo,
                caption=caption,
                reply_markup=reply_markup,
                parse_mode="Markdown",
            )
    except FileNotFoundError:
        logger.warning(
            f"Файл {SUPPORT_PHOTO_PATH} не найден. Отправляется только текст."
        )
        await context.bot.send_message(
            chat_id=target_chat_id,
            text=caption,
            reply_markup=reply_markup,
            parse_mode="Markdown",
        )


async def show_bonus_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    user = update.effective_user
    if query:
        await query.answer()
        if query.message:
            await query.message.delete()
        chat_id = query.message.chat_id if query.message else user.id
    else:
        chat_id = update.message.chat_id
    db_user = db.get_user(user.id)
    if not db_user:
        await context.bot.send_message(
            chat_id=chat_id, text="😕 Кажется, произошел сбой. Давайте начнем сначала!"
        )
        effective_message = query.message if query and query.message else update.message
        fake_update = Update(update.update_id, message=effective_message)
        await start(fake_update, context)
        return
    ref_stats = db.get_referral_stats(user.id)
    bonus_days = db_user["bonus_days_received"]
    ref_link = f"https://t.me/{context.bot.username}?start=ref_{user.id}"
    text = (
        f"**🎁 Бонусная программа**\n\nПриглашайте друзей и получайте бесплатные дни подписки! ✨\n\n"
        f"**Ваша реферальная ссылка:**\n`{ref_link}`\n\n"
        f"**Ваши успехи:**\n▫️ Приглашено друзей: **{ref_stats['count']}**\n▫️ Заработано дней: **{bonus_days}**"
    )
    keyboard = [
        [InlineKeyboardButton("❓ Как это работает?", callback_data="ref_rules")],
        [
            InlineKeyboardButton(
                "🎟️ Активировать промокод", callback_data="enter_promo_start"
            )
        ],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    try:
        with open(PROFILE_PHOTO_PATH, "rb") as photo:
            await context.bot.send_photo(
                chat_id=chat_id,
                photo=photo,
                caption=text,
                parse_mode="Markdown",
                reply_markup=reply_markup,
            )
    except FileNotFoundError:
        await context.bot.send_message(
            chat_id=chat_id, text=text, parse_mode="Markdown", reply_markup=reply_markup
        )


async def show_ref_rules_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query = update.callback_query
    await query.answer()
    text = (
        "**Как работает бонусная программа?**\n\n"
        "1️⃣ **За регистрацию друга:**\nКак только ваш друг получит пробный ключ по вашей ссылке, вы получите **5 бонусных дней**.\n\n"
        "2️⃣ **За покупку друга:**\nВы получаете **20%** от срока, который оплатил ваш друг.\n\n"
        "*(Максимум 50 дней за одну покупку друга)*"
    )
    await query.message.reply_text(text, parse_mode="Markdown")


async def enter_promo_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()

    try:
        if query.message.photo:
            await query.message.delete()
        else:
            await query.edit_message_reply_markup(reply_markup=None)
    except Exception:
        pass

    await query.message.reply_text(
        "Пожалуйста, введите ваш промокод:",
        reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton("❌ Отмена", callback_data="promo_cancel")]]
        ),
    )
    return AWAIT_PROMO_CODE_INPUT


async def process_user_promo_input(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    promo_code_text = update.message.text
    user_id = update.effective_user.id
    promo_data = db.validate_promo_code(promo_code_text, user_id, tariff_key=None)

    if isinstance(promo_data, str):
        await update.message.reply_text(
            f"❌ {promo_data}", reply_markup=MAIN_MENU_MARKUP
        )
        return ConversationHandler.END

    if promo_data["promo_type"] == "bonus_days":
        days_to_add = promo_data["bonus_days"]
        await update.message.reply_text(
            f"✅ Промокод `{promo_data['code']}` успешно применен!\n\n🎁 Начисляю вам *{days_to_add}* бонусных дней...",
            parse_mode="Markdown",
        )
        if await grant_subscription(
            context, user_id, days_to_add, renewal_type="bonus"
        ):
            db.increment_promo_code_usage(promo_data["code"], user_id)
            db.clear_attached_promo(user_id)
            await update.message.reply_text(
                "✅ Дни успешно начислены! Можете проверить подписку в профиле.",
                reply_markup=MAIN_MENU_MARKUP,
            )
        else:
            await update.message.reply_text(
                "❌ Не удалось начислить дни. Обратитесь в поддержку.",
                reply_markup=MAIN_MENU_MARKUP,
            )
        return ConversationHandler.END
    elif promo_data["promo_type"] == "discount":
        db.attach_promo_to_user(user_id, promo_data["code"])
        await update.message.reply_text(
            f"✅ Промокод `{promo_data['code']}` успешно прикреплен к вашему профилю!\n\n"
            f"Ваша скидка в **{promo_data['discount_percent']}%** будет автоматически применена при следующей покупке подписки.",
            reply_markup=MAIN_MENU_MARKUP,
            parse_mode="Markdown",
        )
        return ConversationHandler.END
    else:
        await update.message.reply_text(
            "Неизвестный тип промокода.", reply_markup=MAIN_MENU_MARKUP
        )
        return ConversationHandler.END


async def promo_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("Действие отменено.")
    return ConversationHandler.END


# --- Admin Panel Handlers ---
async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if is_admin(update.effective_user.id):
        await update.message.reply_text(
            "⚙️ **Панель администратора**", reply_markup=ADMIN_MENU_MARKUP
        )


async def show_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user.id):
        return

    stats = db.get_stats()
    text = (
        f"**📊 Статистика по сегментам (БД бота)**\n\n"
        f"👥 **Всего пользователей:** {stats['total_users']}\n\n"
        f"**Активные подписки:**\n"
        f"✅ Платные: *{stats['active_paid']}*\n"
        f"🎁 Платные на бонусе: *{stats['paid_on_bonus']}*\n"
        f"⏳ Триал (новички): *{stats['active_trial']}*\n\n"
        f"**Неактивные подписки:**\n"
        f"❌ Истек (платил): *{stats['expired_paid']}*\n"
        f"❌ Истек (триал): *{stats['expired_trial']}*\n\n"
        f"**Без подписки:**\n"
        f"🆕 Новые (только /start): *{stats['new']}*\n\n"
        f"💰 **Общий доход:** *{stats['total_revenue']:.2f} RUB*"
    )

    marzban_stats = MARZBAN_CLIENT.get_system_stats()
    if marzban_stats:
        total_users_marzban = marzban_stats.get("total_user", "N/A")
        active_users_marzban = marzban_stats.get("users_active", "N/A")

        text += (
            f"\n\n**🤖 Статистика Marzban:**\n"
            f"▫️ Всего пользователей в панели: *{total_users_marzban}*\n"
            f"▫️ Активных в панели: *{active_users_marzban}*"
        )
    await update.message.reply_text(text, parse_mode="Markdown")


async def back_to_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if is_admin(update.effective_user.id):
        await update.message.reply_text(
            "Выход из режима администратора.", reply_markup=MAIN_MENU_MARKUP
        )


async def show_top_referrers(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    if not is_admin(update.effective_user.id):
        return

    top_users = db.get_top_referrers()

    if not top_users:
        await update.message.reply_text(
            "Пока нет пользователей, которые приводили бы друзей."
        )
        return

    text = "**🏆 Топ-10 рефоводов по доходу**\n\n"
    for i, user in enumerate(top_users):
        username = (
            f"@{escape_markdown(user['username'])}"
            if user["username"]
            else f"ID: `{user['telegram_id']}`"
        )
        referral_count = user["referral_count"]
        bonus_days = user["bonus_days_received"]
        revenue = user["total_referral_revenue"]

        text += (
            f"**{i+1}.** {username}\n"
            f"   ▫️ Пригласил: **{referral_count}** чел.\n"
            f"   ▫️ Заработал дней: **{bonus_days}** дн.\n"
            f"   💰 **Принес прибыли: {revenue:.2f} RUB**\n\n"
        )

    await update.message.reply_text(text, parse_mode="Markdown")


async def manage_users_entry(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text(
        "Введите Telegram ID пользователя для управления.\n\nДля отмены введите /cancel"
    )
    return AWAIT_ID_INPUT


async def all_users_entry(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await show_all_users_paginated(update, context, page=1)
    return SHOW_USER_LIST


async def show_all_users_paginated(update_or_query, context, page=1):
    users, total_pages = db.get_all_users_paginated(page=page)
    text = f"**👥 Список пользователей (Страница {page} из {total_pages})**"
    keyboard = [
        [
            InlineKeyboardButton(
                f"{u['full_name'] or 'N/A'} (@{u['username'] or 'N/A'})",
                callback_data=f"manage_user:{u['telegram_id']}",
            )
        ]
        for u in users
    ]
    nav = []
    if page > 1:
        nav.append(
            InlineKeyboardButton("⬅️ Пред.", callback_data=f"users_page:{page-1}")
        )
    if total_pages > 1:
        nav.append(
            InlineKeyboardButton(f"Стр. {page}/{total_pages}", callback_data="noop")
        )
    if page < total_pages:
        nav.append(
            InlineKeyboardButton("След. ➡️", callback_data=f"users_page:{page+1}")
        )
    if nav:
        keyboard.append(nav)
    reply_markup = InlineKeyboardMarkup(keyboard)
    if hasattr(update_or_query, "callback_query") and update_or_query.callback_query:
        await update_or_query.callback_query.edit_message_text(
            text, reply_markup=reply_markup, parse_mode="Markdown"
        )
    else:
        await update_or_query.message.reply_text(
            text, reply_markup=reply_markup, parse_mode="Markdown"
        )


async def all_users_page_callback(update, context):
    query = update.callback_query
    await query.answer()
    await show_all_users_paginated(update, context, page=int(query.data.split(":")[1]))
    return SHOW_USER_LIST


async def receive_user_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    message = update.message
    try:
        user_id = int(message.text)
    except (ValueError, TypeError):
        await message.reply_text("❌ **Ошибка:** ID должен состоять только из цифр.")
        return AWAIT_ID_INPUT
    await show_user_management_menu(message, context, user_id)
    return MANAGE_USER_MENU


async def show_user_management_menu(update_or_message, context, user_id=None):
    query = getattr(update_or_message, "callback_query", None)
    message = getattr(update_or_message, "message", update_or_message)
    if query:
        await query.answer()
        try:
            user_id = int(query.data.split(":")[1])
        except (IndexError, ValueError):
            user_id = context.user_data.get("managed_user_id")
    if not user_id:
        await message.reply_text("Ошибка: ID пользователя не определен.")
        return ConversationHandler.END
    context.user_data["managed_user_id"] = user_id
    user = db.get_user(user_id)
    if not user:
        text = f"❌ Пользователь с ID `{user_id}` не найден."
        edit_target = query.edit_message_text if query else message.reply_text
        await edit_target(text, parse_mode="Markdown")
        return AWAIT_ID_INPUT if not query else ConversationHandler.END
    service = db.get_user_active_service(user["id"])
    safe_full_name = escape_markdown(user["full_name"] or "Имя не указано")
    safe_username = (
        f"@{escape_markdown(user['username'])}" if user["username"] else "не указан"
    )
    info_text = f"👤 **Управление пользователем**\n\n**Профиль:**\n▫️ **Имя:** {safe_full_name}\n▫️ **Username:** {safe_username}\n▫️ **ID:** `{user_id}`\n\n"
    if service:
        expiry_date = datetime.fromisoformat(service["expiry_date"]).strftime(
            "%d.%m.%Y %H:%M"
        )
        info_text += (
            f"🔑 **Подписка:**\n▫️ **Статус:** Активна\n▫️ **Истекает:** *{expiry_date}*"
        )
    else:
        info_text += "🔑 **Подписка:**\n▫️ **Статус:** Неактивна или отсутствует"
    history = db.get_payment_history(user_id, limit=3)
    history_text = "\n\n**🧾 История платежей (последние 3):**\n"
    if not history:
        history_text += "_Платежей не найдено._"
    else:
        for p in history:
            p_date = datetime.fromisoformat(p["payment_date"]).strftime("%d.%m.%Y")
            tariff_desc, payment_method = escape_markdown(
                str(p["tariff_description"])
            ), escape_markdown(str(p["payment_method"]))
            history_text += f"• `{p_date}`: {tariff_desc} ({p['amount_rub']} RUB, {payment_method})\n"
    keyboard = [
        [
            InlineKeyboardButton(
                f"✅ Подтвердить оплату: {desc}",
                callback_data=f"confirm:{key}:{user_id}",
            )
        ]
        for key, (desc, _, _, _) in config.TARIFFS.items()
    ]
    keyboard.append(
        [
            InlineKeyboardButton(
                "✅ Оплатил: Свой тариф", callback_data=f"confirm_custom:{user_id}"
            )
        ]
    )
    keyboard.append(
        [
            InlineKeyboardButton(
                "✏️ Ручное изменение подписки", callback_data=f"manual_control:{user_id}"
            )
        ]
    )
    keyboard.append([InlineKeyboardButton("⬅️ К списку", callback_data="back_to_list")])
    final_text, reply_markup = info_text + history_text, InlineKeyboardMarkup(keyboard)
    edit_target = query.edit_message_text if query else message.reply_text
    await edit_target(final_text, reply_markup=reply_markup, parse_mode="Markdown")
    return MANAGE_USER_MENU


async def confirm_payment_start(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    query = update.callback_query
    await query.answer()
    _, tariff_key, user_id_str = query.data.split(":")
    context.user_data["managed_user_id"] = int(user_id_str)
    context.user_data["admin_confirm_flow"] = {
        "type": "standard",
        "tariff_key": tariff_key,
    }
    # Переходим к выбору промокода
    return await admin_select_promo_for_payment(update, context)


async def confirm_custom_payment_start(
    update: Update, context: ContextTypes.DEFAULT_TYPE
):
    query = update.callback_query
    await query.answer()
    user_id = int(query.data.split(":")[1])
    context.user_data["managed_user_id"] = user_id
    context.user_data["admin_confirm_flow"] = {"type": "custom"}
    await query.edit_message_text("На какое количество месяцев была оплата?")
    return AWAIT_CUSTOM_ADMIN_MONTHS


async def confirm_custom_payment_months(
    update: Update, context: ContextTypes.DEFAULT_TYPE
):
    try:
        months = int(update.message.text)
        if months <= 0:
            raise ValueError
    except (ValueError, TypeError):
        await update.message.reply_text(
            "Это не число. Введите корректное количество месяцев."
        )
        return AWAIT_CUSTOM_ADMIN_MONTHS
    context.user_data["admin_confirm_flow"]["months"] = months
    # Переходим к выбору промокода
    return await admin_select_promo_for_payment(update, context, is_from_message=True)


async def admin_select_promo_for_payment(
    update: Update, context: ContextTypes.DEFAULT_TYPE, is_from_message: bool = False
) -> int:
    """Отображает список активных скидочных промокодов для выбора админом."""
    query = update.callback_query
    user_id = context.user_data["managed_user_id"]

    all_promos = db.get_all_promo_codes()
    discount_promos = [
        p for p in all_promos if p["promo_type"] == "discount" and p["is_active"]
    ]

    keyboard = []
    flow_data = context.user_data["admin_confirm_flow"]
    tariff_key_for_validation = flow_data.get("tariff_key")

    # Если это кастомный тариф, вычислим его заранее для валидации
    if flow_data["type"] == "custom" and flow_data.get("months"):
        tariff_key_for_validation = (
            "custom"  # Используем "custom" как ключ для проверки
        )

    for promo in discount_promos:
        # Проверяем валидность промокода для конкретного пользователя и тарифа
        validation_result = db.validate_promo_code(
            promo["code"], user_id, tariff_key_for_validation
        )
        if isinstance(validation_result, dict):  # Промокод валиден
            keyboard.append(
                [
                    InlineKeyboardButton(
                        f"{promo['code']} ({promo['discount_percent']}%)",
                        callback_data=f"admin_promo_select:{promo['id']}",
                    )
                ]
            )

    keyboard.append(
        [InlineKeyboardButton("Без промокода", callback_data="admin_promo_select:none")]
    )
    keyboard.append(
        [InlineKeyboardButton("❌ Отмена", callback_data="cancel_admin_op")]
    )

    text = (
        "Был ли использован промокод? Выберите из списка или нажмите 'Без промокода':"
    )

    if query and not is_from_message:
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
    else:  # Если пришло от MessageHandler (например, после ввода месяцев для кастомного тарифа)
        await update.message.reply_text(
            text, reply_markup=InlineKeyboardMarkup(keyboard)
        )

    return AWAIT_ADMIN_PROMO_SELECTION


async def process_admin_promo_selection(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Обрабатывает выбор промокода админом и вызывает process_successful_payment."""
    query = update.callback_query
    await query.answer()
    choice_parts = query.data.split(":")

    user_id_to_grant = context.user_data["managed_user_id"]
    flow_data = context.user_data["admin_confirm_flow"]

    tariff_key_for_log = flow_data.get("tariff_key")
    custom_months = flow_data.get("months", 0)

    original_price = 0
    if flow_data["type"] == "custom":
        tariff_key_for_log = "custom"
        original_price = calculate_custom_tariff(custom_months)["price"]
    else:
        _, original_price, _, _ = config.TARIFFS[tariff_key_for_log]

    final_price = original_price

    context.user_data.pop("applied_promo", None)

    if choice_parts[1] != "none":
        promo_id = int(choice_parts[1])
        promo_row = (
            db.get_db_connection()
            .execute("SELECT * FROM promo_codes WHERE id = ?", (promo_id,))
            .fetchone()
        )

        if promo_row:
            promo_code_obj = dict(promo_row)
            validation_result = db.validate_promo_code(
                promo_code_obj["code"], user_id_to_grant, tariff_key_for_log
            )

            if isinstance(validation_result, dict):
                final_price = round(
                    original_price * (1 - promo_code_obj["discount_percent"] / 100)
                )
                context.user_data["applied_promo"] = promo_code_obj
                logger.info(
                    f"Admin applied promo '{promo_code_obj['code']}' for user {user_id_to_grant}. Final: {final_price}"
                )
            else:
                await query.message.reply_text(
                    f"⚠️ Промокод `{promo_code_obj['code']}` невалиден: {validation_result}. Применяется полная стоимость.",
                    parse_mode="Markdown",
                )

    await query.edit_message_text(
        f"⏳ Подтверждаю платеж для `{user_id_to_grant}`...\n"
        f"Окончательная цена: **{final_price} ₽**",
        parse_mode="Markdown",
    )

    await process_successful_payment(
        context,
        context.user_data,
        user_id_to_grant,
        tariff_key=tariff_key_for_log,
        method="manual_admin",
        custom_months=custom_months,
        override_price=final_price,
    )

    await query.message.reply_text(
        f"✅ Платеж для `{user_id_to_grant}` успешно подтвержден! Пользователь уведомлен.",
        reply_markup=ADMIN_MENU_MARKUP,
        parse_mode="Markdown",
    )

    context.user_data.clear()
    return ConversationHandler.END


async def manual_control_callback(update, context):
    query = update.callback_query
    await query.answer()
    _, user_id_str = query.data.split(":")
    context.user_data["managed_user_id"] = int(user_id_str)
    keyboard = [
        [
            InlineKeyboardButton("➕ Продлить (добавить дни)", callback_data="extend"),
            InlineKeyboardButton("➖ Сократить (отнять дни)", callback_data="shorten"),
        ],
        [
            InlineKeyboardButton(
                "⬅️ Назад к карточке", callback_data=f"manage_user:{user_id_str}"
            )
        ],
    ]
    await query.edit_message_text(
        "✏️ **Ручное управление подпиской**\n\nВыберите действие:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
    return AWAIT_MANUAL_ACTION


async def receive_action(update, context):
    query = update.callback_query
    await query.answer()
    context.user_data["action"] = query.data
    action_text = "продлить" if query.data == "extend" else "сократить"
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton("❌ Отмена", callback_data="manual_days_cancel")]]
    )
    await query.edit_message_text(
        f"На сколько дней вы хотите **{action_text}** подписку?\n\nОтправьте число в чат. Для отмены нажмите кнопку ниже.",
        reply_markup=keyboard,
        parse_mode="Markdown",
    )
    return AWAIT_MANUAL_DAYS


async def receive_days(update, context):
    try:
        days_to_change = int(update.message.text)
    except ValueError:
        await update.message.reply_text(
            "Это не число. Введите количество дней, например: `30`"
        )
        return AWAIT_MANUAL_DAYS
    action, user_id = context.user_data.get("action"), context.user_data.get(
        "managed_user_id"
    )
    if not action or not user_id:
        await update.message.reply_text(
            "❌ Сессия истекла.", reply_markup=ADMIN_MENU_MARKUP
        )
        context.user_data.clear()
        return ConversationHandler.END
    if action == "shorten":
        days_to_change = -days_to_change
    await update.message.reply_text("⏳ Обновляю подписку...")
    if await grant_subscription(
        context, user_id, days_to_change, renewal_type="manual_admin"
    ):
        op_text = "продлена" if days_to_change > 0 else "сокращена"
        message_to_user = (
            f"✅ Ваша подписка была успешно {op_text} на *{abs(days_to_change)}* дн.!"
        )
        await send_notification(context, user_id, message_to_user)
        await update.message.reply_text(
            f"✅ Успешно! Подписка для `{user_id}` изменена. Пользователь уведомлен.",
            reply_markup=ADMIN_MENU_MARKUP,
            parse_mode="Markdown",
        )
    else:
        await update.message.reply_text(
            "❌ Не удалось изменить подписку.", reply_markup=ADMIN_MENU_MARKUP
        )
    context.user_data.clear()
    return ConversationHandler.END


async def back_to_list_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await show_all_users_paginated(update, context, page=1)
    return SHOW_USER_LIST


async def cancel_admin_conversation(update, context):
    if query := update.callback_query:
        await query.answer()
        await query.edit_message_text("Действие отменено.")
    else:
        await update.message.reply_text(
            "Действие отменено.", reply_markup=ADMIN_MENU_MARKUP
        )
    context.user_data.clear()
    return ConversationHandler.END


async def cancel_to_admin_menu(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    if query := update.callback_query:
        await query.answer()
        await query.edit_message_text("Действие отменено. Вы в панели администратора.")
    else:
        await update.message.reply_text(
            "Действие отменено. Вы в панели администратора.",
            reply_markup=ADMIN_MENU_MARKUP,
        )
    context.user_data.clear()
    return ConversationHandler.END


async def mass_action_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END
    text = "📢 **Рассылки и Акции**\n\nВыберите сегмент пользователей для массового действия:"
    keyboard = [
        [
            InlineKeyboardButton(
                "👥 Все пользователи", callback_data="mass_action_segment:all"
            )
        ],
        [
            InlineKeyboardButton(
                "🆕 Новые (только /start)", callback_data="mass_action_segment:new"
            )
        ],
        [
            InlineKeyboardButton(
                "✅ Активные платные", callback_data="mass_action_segment:paid"
            )
        ],
        [
            InlineKeyboardButton(
                "🎁 Платные на бонусе",
                callback_data="mass_action_segment:paid_on_bonus",
            )
        ],
        [
            InlineKeyboardButton(
                "⏳ Триал (новички)", callback_data="mass_action_segment:trial"
            )
        ],
        [
            InlineKeyboardButton(
                "❌ Истек (но платил)", callback_data="mass_action_segment:expired_paid"
            )
        ],
        [
            InlineKeyboardButton(
                "❌ Истек (только триал)",
                callback_data="mass_action_segment:expired_trial",
            )
        ],
        [InlineKeyboardButton("Отмена", callback_data="mass_action_cancel")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    if query := update.callback_query:
        await query.answer()
        await query.edit_message_text(text, reply_markup=reply_markup)
    else:
        await update.message.reply_text(text, reply_markup=reply_markup)
    return SELECT_SEGMENT


async def select_segment_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    query = update.callback_query
    await query.answer()
    context.user_data["mass_action_segment"] = query.data.split(":")[1]
    text = "Теперь выберите действие:"
    keyboard = [
        [
            InlineKeyboardButton(
                "✉️ Отправить сообщение", callback_data="mass_action_action:message"
            )
        ],
        [
            InlineKeyboardButton(
                "➕ Добавить дни подписки", callback_data="mass_action_action:add_days"
            )
        ],
        [InlineKeyboardButton("⬅️ Назад", callback_data="mass_action_back_to_segment")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await query.edit_message_text(text, reply_markup=reply_markup)
    return SELECT_ACTION


async def select_action_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    query = update.callback_query
    await query.answer()
    action = query.data.split(":")[1]
    context.user_data["mass_action_action"] = action
    if action == "message":
        await query.edit_message_text(
            "Введите текст для рассылки. Вы можете использовать Markdown для форматирования."
        )
        return AWAIT_MESSAGE_TEXT
    elif action == "add_days":
        await query.edit_message_text(
            "Введите количество дней для начисления (например, 7)."
        )
        return AWAIT_DAYS_TO_ADD
    return ConversationHandler.END


async def show_confirmation_for_mass_action(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    segment, action = context.user_data.get(
        "mass_action_segment"
    ), context.user_data.get("mass_action_action")
    user_count = db.get_users_count_by_segment(segment)
    if action == "message":
        action_desc = f"отправить сообщение:\n\n---\n{context.user_data.get('mass_action_text', '')}\n---"
    elif action == "add_days":
        action_desc = (
            f"начислить *{context.user_data.get('mass_action_days', 0)}* дней подписки"
        )
    else:
        return ConversationHandler.END
    segment_map = {
        "all": "всем пользователям",
        "new": "новым пользователям (только /start)",
        "trial": "новичкам на триале",
        "paid": "активным платным подписчикам",
        "paid_on_bonus": "платным пользователям на бонусной подписке",
        "expired_paid": "тем, у кого истекла подписка (но раньше платили)",
        "expired_trial": "тем, у кого истекла триал-подписка (не платили)",
    }
    text = f"**Подтвердите действие**\n\nВы собираетесь {action_desc} для сегмента «{segment_map.get(segment, 'Неизвестный сегмент')}».\n\n👥 Это затронет примерно *{user_count}* пользователей.\n\nВы уверены?"
    keyboard = [
        [InlineKeyboardButton("✅ Да, выполнить", callback_data="mass_action_confirm")],
        [InlineKeyboardButton("❌ Нет, отменить", callback_data="mass_action_cancel")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        text, parse_mode="Markdown", reply_markup=reply_markup
    )
    return CONFIRM_ACTION


async def receive_message_text(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    context.user_data["mass_action_text"] = update.message.text
    return await show_confirmation_for_mass_action(update, context)


async def receive_days_to_add(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    try:
        days = int(update.message.text)
        if days <= 0:
            await update.message.reply_text(
                "Количество дней должно быть положительным числом."
            )
            return AWAIT_DAYS_TO_ADD
        context.user_data["mass_action_days"] = days
        return await show_confirmation_for_mass_action(update, context)
    except (ValueError, TypeError):
        await update.message.reply_text("Пожалуйста, введите целое число.")
        return AWAIT_DAYS_TO_ADD


async def run_mass_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    segment, action = context.user_data.get(
        "mass_action_segment"
    ), context.user_data.get("mass_action_action")
    await query.edit_message_text(
        "⏳ Начинаю операцию... Это может занять некоторое время."
    )
    user_ids = db.get_user_ids_by_segment(segment)
    success_count, fail_count = 0, 0
    if action == "message":
        message_text = context.user_data.get("mass_action_text")
        for user_id in user_ids:
            if await send_notification(context, user_id, message_text):
                success_count += 1
            else:
                fail_count += 1
            await asyncio.sleep(0.1)
    elif action == "add_days":
        days_to_add = context.user_data.get("mass_action_days")
        for user_id in user_ids:
            if await grant_subscription(context, user_id, days_to_add, "bonus"):
                success_count += 1
                await send_notification(
                    context,
                    user_id,
                    f"🎁 Вам начислено *{days_to_add}* бонусных дней подписки!",
                )
            else:
                fail_count += 1
            await asyncio.sleep(0.1)
    report_text = f"✅ **Операция завершена**\n\nУспешно: *{success_count}*\nНеуспешно: *{fail_count}*"
    await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=report_text,
        parse_mode="Markdown",
        reply_markup=ADMIN_MENU_MARKUP,
    )
    context.user_data.clear()
    return ConversationHandler.END


async def cancel_mass_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("Действие отменено.", reply_markup=None)
    context.user_data.clear()
    return ConversationHandler.END


async def _format_promo_list_text_and_keyboard(context: ContextTypes.DEFAULT_TYPE):
    codes = db.get_all_promo_codes()
    text = "⚙️ **Управление промокодами**\n\n"
    keyboard = []

    if not codes:
        text += "Промокодов пока нет."
    else:
        segment_map = {
            "all": "Все",
            "new": "Новые",
            "trial": "Триал",
            "paid": "Платные",
            "paid_on_bonus": "Платные на бонусе",
            "expired_paid": "Истек (платил)",
            "expired_trial": "Истек (триал)",
        }

        for code_row in codes:
            code = dict(code_row)
            status_icon = "✅" if code.get("is_active", 1) else "❌"
            uses_limit = "∞" if code.get("max_uses", 0) == 0 else code.get("max_uses")

            details = ""
            if code.get("promo_type") == "bonus_days":
                details = f"🎁 **{code.get('bonus_days', 0)} дней**"
            else:
                details = f"💰 **{code.get('discount_percent', 0)}%**"

            target_segments_str = code.get("target_segment")
            segment_text = "N/A"
            if target_segments_str:
                target_segments = target_segments_str.split(",")
                segment_names = [segment_map.get(s, s) for s in target_segments]
                segment_text = ", ".join(segment_names)

            text += (
                f"{status_icon} `{code['code']}`: {details}\n"
                f"   ▫️ Сегмент: **{segment_text}**\n"
                f"   ▫️ Исп: **{code.get('current_uses', 0)}/{uses_limit}**\n\n"
            )

            keyboard.append(
                [
                    InlineKeyboardButton(
                        f"{'Деактивировать' if code.get('is_active', 1) else 'Активировать'} {code['code']}",
                        callback_data=f"promo_toggle:{code['id']}",
                    ),
                    InlineKeyboardButton(
                        f"🗑️ Удалить {code['code']}",
                        callback_data=f"promo_delete:{code['id']}",
                    ),
                ]
            )

    keyboard.append(
        [InlineKeyboardButton("➕ Добавить новый промокод", callback_data="promo_add")]
    )
    return text, InlineKeyboardMarkup(keyboard)


async def promo_admin_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text, reply_markup = await _format_promo_list_text_and_keyboard(context)
    if query := update.callback_query:
        await query.answer()
        await query.edit_message_text(
            text, reply_markup=reply_markup, parse_mode="Markdown"
        )
    else:
        await update.message.reply_text(
            text, reply_markup=reply_markup, parse_mode="Markdown"
        )
    return PROMO_MENU


async def promo_action_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    query = update.callback_query
    action, promo_id_str = query.data.split(":")
    promo_id = int(promo_id_str)
    if action == "promo_delete":
        db.delete_promo_code(promo_id)
        await query.answer("Промокод удален!")
    elif action == "promo_toggle":
        db.toggle_promo_code_status(promo_id)
        await query.answer("Статус изменен!")
    text, reply_markup = await _format_promo_list_text_and_keyboard(context)
    await query.edit_message_text(
        text, reply_markup=reply_markup, parse_mode="Markdown"
    )
    return PROMO_MENU


async def show_segment_selection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отображает меню выбора сегментов с галочками."""
    selected_segments = context.user_data.get("selected_promo_segments", set())

    segment_map = {
        "all": "👥 Для всех пользователей",
        "new": "🆕 Для новых",
        "paid": "✅ Платные",
        "paid_on_bonus": "🎁 Платные на бонусе",
        "trial": "⏳ Триал",
        "expired_paid": "❌ Истек (платил)",
        "expired_trial": "❌ Истек (триал)",
    }

    keyboard = []
    text_all = (
        f"✅ {segment_map['all']}" if "all" in selected_segments else segment_map["all"]
    )
    keyboard.append([InlineKeyboardButton(text_all, callback_data="promo_segment:all")])

    for key, text in segment_map.items():
        if key == "all":
            continue
        button_text = f"✅ {text}" if key in selected_segments else text
        keyboard.append(
            [InlineKeyboardButton(button_text, callback_data=f"promo_segment:{key}")]
        )

    keyboard.append(
        [InlineKeyboardButton("➡️ Далее", callback_data="promo_segment:done")]
    )

    text_message = "**Шаг 4/8: Выберите один или несколько сегментов**"

    if update.callback_query:
        await update.callback_query.edit_message_text(
            text_message,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown",
        )
    else:
        await update.message.reply_text(
            text_message,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown",
        )


async def promo_add_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    context.user_data["new_promo"] = {}
    await query.edit_message_text(
        "**Шаг 1/8: Введите текст промокода**", parse_mode="Markdown"
    )
    return PROMO_AWAIT_CODE


async def receive_promo_code(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    code = update.message.text.upper()
    if db.validate_promo_code(code, 0, None) != "Промокод не найден.":
        await update.message.reply_text("❌ Промокод с таким текстом уже существует.")
        return PROMO_AWAIT_CODE
    context.user_data["new_promo"]["code"] = code
    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Скидка в %", callback_data="promo_type:discount")],
            [
                InlineKeyboardButton(
                    "Бонусные дни", callback_data="promo_type:bonus_days"
                )
            ],
        ]
    )
    await update.message.reply_text(
        "**Шаг 2/8: Выберите тип промокода**",
        reply_markup=keyboard,
        parse_mode="Markdown",
    )
    return PROMO_AWAIT_TYPE


async def receive_promo_type(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    promo_type = query.data.split(":")[1]
    context.user_data["new_promo"]["promo_type"] = promo_type
    if promo_type == "discount":
        await query.edit_message_text(
            "**Шаг 3/8: Введите процент скидки (1-99)**", parse_mode="Markdown"
        )
    else:
        await query.edit_message_text(
            "**Шаг 3/8: Введите количество бонусных дней**", parse_mode="Markdown"
        )
    return PROMO_AWAIT_VALUE


async def receive_promo_value(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    try:
        value = int(update.message.text)
        if value <= 0:
            raise ValueError
        promo_data = context.user_data["new_promo"]
        if promo_data["promo_type"] == "discount":
            if not 1 <= value <= 99:
                raise ValueError
            promo_data["discount"] = value
        else:
            promo_data["bonus_days"] = value
        context.user_data["selected_promo_segments"] = set()
        await show_segment_selection(update, context)
        return PROMO_AWAIT_SEGMENT
    except (ValueError, TypeError):
        await update.message.reply_text("Неверное значение.")
        return PROMO_AWAIT_VALUE


async def receive_promo_discount(  # Эта функция не используется после изменений в PROMO_AWAIT_VALUE
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    try:
        discount = int(update.message.text)
        if not 1 <= discount <= 99:
            raise ValueError

        promo_data = context.user_data["new_promo"]
        promo_data["discount"] = discount
        promo_data["uses"] = 0

        db.create_promo_code(
            code=promo_data["code"],
            discount=promo_data["discount"],
            segment=promo_data["segment"],
            max_uses=promo_data["uses"],
        )
        await update.message.reply_text(
            f"✅ Промокод `{promo_data['code']}` успешно создан!"
        )
        context.user_data.clear()
        await promo_admin_start(update, context)
        return ConversationHandler.END

    except (ValueError, TypeError):
        await update.message.reply_text(
            "Неверное значение. Введите целое число от 1 до 99."
        )
        return PROMO_AWAIT_VALUE


async def receive_promo_segment_choice(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    query = update.callback_query
    await query.answer()
    choice = query.data.split(":")[1]

    selected_segments = context.user_data.get("selected_promo_segments", set())

    if choice == "done":
        if not selected_segments:
            await query.answer("Вы не выбрали ни одного сегмента!", show_alert=True)
            return PROMO_AWAIT_SEGMENT

        context.user_data["new_promo"]["segment"] = ",".join(selected_segments)

        if context.user_data["new_promo"]["promo_type"] == "bonus_days":
            await query.edit_message_text(
                "**Шаг 5/8: Введите общее количество использований (0 для бесконечного)**",
                parse_mode="Markdown",
            )
            return PROMO_AWAIT_USES
        else:
            keyboard = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "На все тарифы", callback_data="promo_tariffs:all"
                        )
                    ],
                    [
                        InlineKeyboardButton(
                            "Только на выбранные", callback_data="promo_tariffs:select"
                        )
                    ],
                ]
            )
            await query.edit_message_text(
                "**Шаг 5/8: Промокод действует на все тарифы?**",
                reply_markup=keyboard,
                parse_mode="Markdown",
            )
            return PROMO_AWAIT_TARIFFS

    if choice == "all":
        selected_segments.clear()
        selected_segments.add("all")
    else:
        selected_segments.discard("all")
        if choice in selected_segments:
            selected_segments.remove(choice)
        else:
            selected_segments.add(choice)

    await show_segment_selection(update, context)
    return PROMO_AWAIT_SEGMENT


async def receive_promo_tariffs(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    query = update.callback_query
    choice = query.data.split(":")[1]
    if choice == "all":
        context.user_data["new_promo"]["tariffs"] = None
        await query.edit_message_text(
            "**Шаг 6/8: Введите общее количество использований (0 для бесконечного)**",
            parse_mode="Markdown",
        )
        return PROMO_AWAIT_USES

    else:  # select
        text = "Выберите один или несколько тарифов, для которых будет действовать скидка (можно нажать несколько):"
        keyboard = [
            [
                InlineKeyboardButton(
                    f"{desc}", callback_data=f"select_promo_tariff:{key}"
                )
            ]
            for key, (desc, _, _, _) in config.TARIFFS.items()
        ]
        keyboard.append(
            [
                InlineKeyboardButton(
                    "✅ Готово", callback_data="select_promo_tariff:done"
                )
            ]
        )
        context.user_data["selected_promo_tariffs"] = set()
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
        return PROMO_AWAIT_TARIFFS


async def select_promo_tariff_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    query = update.callback_query
    choice = query.data.split(":")[1]
    selected_tariffs = context.user_data["selected_promo_tariffs"]

    if choice == "done":
        if not selected_tariffs:
            await query.answer("Вы не выбрали ни одного тарифа!", show_alert=True)
            return PROMO_AWAIT_TARIFFS
        context.user_data["new_promo"]["tariffs"] = ",".join(selected_tariffs)
        await query.edit_message_text(
            "**Шаг 6/8: Введите общее количество использований (0 для бесконечного)**",
            parse_mode="Markdown",
        )
        return PROMO_AWAIT_USES

    if choice in selected_tariffs:
        selected_tariffs.remove(choice)
        await query.answer(f"Тариф {choice} убран")
    else:
        selected_tariffs.add(choice)
        await query.answer(f"Тариф {choice} добавлен")

    keyboard = []
    for key, (desc, _, _, _) in config.TARIFFS.items():
        text = f"✅ {desc}" if key in selected_tariffs else f"{desc}"
        keyboard.append(
            [InlineKeyboardButton(text, callback_data=f"select_promo_tariff:{key}")]
        )
    keyboard.append(
        [InlineKeyboardButton("✅ Готово", callback_data="select_promo_tariff:done")]
    )
    await query.edit_message_reply_markup(reply_markup=InlineKeyboardMarkup(keyboard))
    return PROMO_AWAIT_TARIFFS


async def receive_promo_uses(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        uses = int(update.message.text)
        if uses < 0:
            raise ValueError
        context.user_data["new_promo"]["uses"] = uses
        await update.message.reply_text(
            "**Шаг 7/8: Сколько раз ОДИН пользователь может использовать этот код? (1 для стандарта)**",
            parse_mode="Markdown",
        )
        return PROMO_AWAIT_USES_PER_USER
    except (ValueError, TypeError):
        await update.message.reply_text(
            "Неверное значение. Введите целое положительное число или 0."
        )
        return PROMO_AWAIT_USES


async def receive_promo_uses_per_user(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    try:
        uses_per_user = int(update.message.text)
        if uses_per_user <= 0:
            raise ValueError
        context.user_data["new_promo"]["uses_per_user"] = uses_per_user
        keyboard = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("Бессрочный", callback_data="promo_expiry:none")],
                [
                    InlineKeyboardButton(
                        "Установить дату окончания", callback_data="promo_expiry:set"
                    )
                ],
            ]
        )
        await update.message.reply_text(
            "**Шаг 8/8: Установить срок действия промокода?**",
            reply_markup=keyboard,
            parse_mode="Markdown",
        )
        return PROMO_AWAIT_EXPIRY
    except (ValueError, TypeError):
        await update.message.reply_text(
            "Неверное значение. Введите положительное целое число (минимум 1)."
        )
        return PROMO_AWAIT_USES_PER_USER


async def receive_promo_expiry_choice(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    query = update.callback_query
    choice = query.data.split(":")[1]
    if choice == "none":
        context.user_data["new_promo"]["valid_from"] = None
        context.user_data["new_promo"]["expires_at"] = None
        return await show_confirmation_for_promo(update, context, is_query=True)
    else:
        await query.edit_message_text(
            "Введите дату окончания в формате ДД.ММ.ГГГГ (например: 31.12.2024)"
        )
        return PROMO_AWAIT_EXPIRY


async def receive_promo_expiry_date(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    try:
        date_str = update.message.text
        expiry_dt = datetime.strptime(date_str, "%d.%m.%Y").replace(
            hour=23, minute=59, second=59
        )
        if expiry_dt < datetime.now():
            await update.message.reply_text(
                "❌ Дата окончания не может быть в прошлом."
            )
            return PROMO_AWAIT_EXPIRY

        context.user_data["new_promo"]["valid_from"] = datetime.now().isoformat()
        context.user_data["new_promo"]["expires_at"] = expiry_dt.isoformat()
        return await show_confirmation_for_promo(update, context, is_query=False)

    except ValueError:
        await update.message.reply_text("❌ Неверный формат даты. Введите ДД.ММ.ГГГГ.")
        return PROMO_AWAIT_EXPIRY


async def show_confirmation_for_promo(
    update: Update, context: ContextTypes.DEFAULT_TYPE, is_query: bool
) -> int:
    promo_data = context.user_data.get("new_promo", {})
    if not promo_data:
        return ConversationHandler.END

    text = _format_promo_confirmation_text(promo_data)

    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "✅ Да, создать", callback_data="promo_create_confirm"
                )
            ],
            [InlineKeyboardButton("❌ Отмена", callback_data="promo_create_cancel")],
        ]
    )
    if is_query:
        await update.callback_query.edit_message_text(
            text, reply_markup=keyboard, parse_mode="Markdown"
        )
    else:
        await update.message.reply_text(
            text, reply_markup=keyboard, parse_mode="Markdown"
        )

    return PROMO_AWAIT_CONFIRMATION


def _format_promo_confirmation_text(data):
    promo_type = "Скидка" if data["promo_type"] == "discount" else "Бонусные дни"
    value = (
        f"{data.get('discount', 0)}%"
        if data["promo_type"] == "discount"
        else f"{data.get('bonus_days', 0)} дней"
    )

    segment_map = {
        "all": "Все",
        "new": "Новые",
        "trial": "Триал",
        "paid": "Платные",
        "paid_on_bonus": "Платные на бонусе",
        "expired_paid": "Истек (платил)",
        "expired_trial": "Истек (триал)",
    }

    segments_raw = data.get("segment", "all")
    segment_names = [segment_map.get(s, s) for s in segments_raw.split(",")]
    segment = ", ".join(segment_names)

    tariffs = "Все" if not data.get("tariffs") else data.get("tariffs")
    if data.get("tariffs"):
        tariff_keys = data["tariffs"].split(",")
        tariff_descs = [
            config.TARIFFS[k][0] for k in tariff_keys if k in config.TARIFFS
        ]
        tariffs = ", ".join(tariff_descs)
    else:
        tariffs = "Все"

    max_uses = "бесконечно" if data.get("uses", 0) == 0 else data.get("uses")
    uses_per_user = data.get("uses_per_user", 1)

    expiry_text = "бессрочный"
    if data.get("expires_at"):
        expiry_text = (
            f"до {datetime.fromisoformat(data['expires_at']).strftime('%d.%m.%Y')}"
        )

    text = (
        f"**Подтвердите создание промокода**\n\n"
        f"Код: `{data.get('code')}`\n"
        f"Тип: **{promo_type}**\n"
        f"Значение: **{value}**\n\n"
        f"**Ограничения:**\n"
        f"▫️ Сегмент: **{segment}**\n"
        f"▫️ Тарифы: **{tariffs}**\n"
        f"▫️ Общий лимит: **{max_uses}**\n"
        f"▫️ Лимит на 1 юзера: **{uses_per_user}**\n"
        f"▫️ Срок действия: **{expiry_text}**\n\n"
        f"Всё верно?"
    )
    return text


async def cancel_promo_creation(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    query = update.callback_query
    context.user_data.pop("new_promo", None)
    context.user_data.pop("selected_promo_tariffs", None)
    context.user_data.pop("selected_promo_segments", None)
    return await promo_admin_start(update, context)


async def save_new_promo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    promo_data = context.user_data.pop("new_promo", {})
    context.user_data.pop("selected_promo_tariffs", None)
    context.user_data.pop("selected_promo_segments", None)

    if not promo_data:
        await query.edit_message_text("Ошибка: данные утеряны.")
        return ConversationHandler.END

    promo_data.setdefault("discount", 0)
    promo_data.setdefault("bonus_days", 0)
    promo_data.setdefault("valid_from", None)
    promo_data.setdefault("expires_at", None)
    promo_data.setdefault("owner_id", None)

    if db.create_promo_code(promo_data):
        await query.answer("Промокод успешно создан!", show_alert=True)
    else:
        await query.answer(
            "Ошибка! Промокод с таким текстом уже существует.", show_alert=True
        )

    try:
        await query.message.delete()
    except Exception as e:
        logger.warning(f"Could not delete message on promo save: {e}")

    effective_message = query.message
    fake_update_for_menu = Update(update.update_id, message=effective_message)
    await promo_admin_start(fake_update_for_menu, context)

    return ConversationHandler.END


# =================================================================================
# === ГЛАВНАЯ ФУНКЦИЯ ЗАПУСКА БОТА ===
# =================================================================================


def main():
    global MARZBAN_CLIENT
    db.init_db()

    try:
        MARZBAN_CLIENT = MarzbanAPI(
            config.MARZBAN_URL, config.MARZBAN_USERNAME, config.MARZBAN_PASSWORD
        )
        if MARZBAN_CLIENT.get_system_stats() is None:
            raise ConnectionError("Failed to get system stats from Marzban.")
        logger.info("Successfully connected to Marzban panel.")
    except Exception as e:
        logger.critical(f"CRITICAL FAILURE: Could not initialize Marzban API: {e}")
        return

    application = (
        Application.builder()
        .token(config.TELEGRAM_BOT_TOKEN)
        .read_timeout(30)
        .connect_timeout(30)
        .build()
    )

    application.add_error_handler(error_handler)
    job_queue = application.job_queue
    if job_queue:
        job_queue.run_repeating(
            check_expired_users, interval=timedelta(hours=1), first=60
        )
        job_queue.run_repeating(
            notify_expired_users, interval=timedelta(minutes=5), first=10
        )

    # --- Определение всех диалогов (ConversationHandler) ---

    renewal_conv = ConversationHandler(
        entry_points=[
            MessageHandler(
                filters.TEXT & filters.Regex("^💳 Продлить подписку$"),
                show_renewal_options,
            ),
            CallbackQueryHandler(show_renewal_options, pattern="^start_renewal$"),
        ],
        states={
            SELECT_TARIFF: [
                CallbackQueryHandler(select_tariff_callback, pattern="^select_tariff:")
            ],
            AWAIT_CUSTOM_MONTHS: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND, process_custom_tariff_months
                )
            ],
            AWAIT_CUSTOM_CONFIRM: [
                CallbackQueryHandler(
                    confirm_custom_tariff_callback, pattern="^custom_confirm$"
                ),
                CallbackQueryHandler(show_renewal_options, pattern="^back_to_tariffs$"),
            ],
            # ИЗМЕНЕНИЕ: Добавлен новый обработчик и состояние
            SELECT_PAYMENT_METHOD: [
                CallbackQueryHandler(
                    yookassa_payment_callback, pattern="^pay_method_yookassa$"
                ),
                CallbackQueryHandler(
                    manual_payment_callback, pattern="^pay_method_manual$"
                ),
                CallbackQueryHandler(
                    show_asset_selection_callback, pattern="^pay_method_crypto$"
                ),
                CallbackQueryHandler(show_renewal_options, pattern="^back_to_tariffs$"),
            ],
            AWAIT_YOOKASSA_CHECK: [
                CallbackQueryHandler(
                    check_yookassa_payment_callback, pattern="^check_yookassa_payment$"
                ),
                CallbackQueryHandler(
                    show_payment_method_selection, pattern="^back_to_payment_methods$"
                ),
                CallbackQueryHandler(cancel_payment_flow, pattern="^cancel_invoice$"),
            ],
            SELECT_ASSET: [
                CallbackQueryHandler(select_asset_callback, pattern="^select_asset:"),
                CallbackQueryHandler(
                    show_payment_method_selection, pattern="^back_to_payment_methods$"
                ),
            ],
            AWAIT_PAYMENT_CHECK: [
                CallbackQueryHandler(check_payment_callback, pattern="^check_payment$"),
                CallbackQueryHandler(
                    show_asset_selection_callback, pattern="^change_currency$"
                ),
                CallbackQueryHandler(cancel_payment_flow, pattern="^cancel_invoice$"),
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_payment_flow)],
        allow_reentry=True,
    )

    promo_input_conv = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(enter_promo_start, pattern="^enter_promo_start$"),
        ],
        states={
            AWAIT_PROMO_CODE_INPUT: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND, process_user_promo_input
                ),
                CallbackQueryHandler(promo_cancel, pattern="^promo_cancel$"),
            ],
        },
        fallbacks=[CommandHandler("cancel", promo_cancel)],
        allow_reentry=True,
    )

    admin_conv = ConversationHandler(
        entry_points=[
            MessageHandler(
                filters.TEXT & filters.Regex("^👤 Найти пользователя$"),
                manage_users_entry,
            ),
            MessageHandler(
                filters.TEXT & filters.Regex("^👥 Список всех$"), all_users_entry
            ),
        ],
        states={
            AWAIT_ID_INPUT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_user_id)
            ],
            SHOW_USER_LIST: [
                CallbackQueryHandler(all_users_page_callback, pattern="^users_page:"),
                CallbackQueryHandler(
                    show_user_management_menu, pattern="^manage_user:"
                ),
            ],
            MANAGE_USER_MENU: [
                CallbackQueryHandler(confirm_payment_start, pattern="^confirm:"),
                CallbackQueryHandler(
                    confirm_custom_payment_start, pattern="^confirm_custom:"
                ),
                CallbackQueryHandler(
                    manual_control_callback, pattern="^manual_control:"
                ),
                CallbackQueryHandler(back_to_list_callback, pattern="^back_to_list$"),
            ],
            AWAIT_CUSTOM_ADMIN_MONTHS: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND, confirm_custom_payment_months
                )
            ],
            AWAIT_ADMIN_PROMO_SELECTION: [
                CallbackQueryHandler(
                    process_admin_promo_selection, pattern="^admin_promo_select:"
                ),
                CallbackQueryHandler(
                    cancel_admin_conversation, pattern="^cancel_admin_op$"
                ),
            ],
            AWAIT_MANUAL_ACTION: [
                CallbackQueryHandler(receive_action, pattern="^(extend|shorten)$"),
                CallbackQueryHandler(
                    show_user_management_menu, pattern="^manage_user:"
                ),
            ],
            AWAIT_MANUAL_DAYS: [
                CallbackQueryHandler(
                    cancel_to_admin_menu, pattern="^manual_days_cancel$"
                ),
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_days),
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_to_admin_menu)],
        allow_reentry=True,
    )

    mass_action_conv = ConversationHandler(
        entry_points=[
            MessageHandler(
                filters.TEXT & filters.Regex("^📢 Рассылки и Акции$"), mass_action_start
            )
        ],
        states={
            SELECT_SEGMENT: [
                CallbackQueryHandler(
                    select_segment_callback, pattern="^mass_action_segment:"
                ),
                CallbackQueryHandler(
                    cancel_mass_action, pattern="^mass_action_cancel$"
                ),
            ],
            SELECT_ACTION: [
                CallbackQueryHandler(
                    select_action_callback, pattern="^mass_action_action:"
                ),
                CallbackQueryHandler(
                    mass_action_start, pattern="^mass_action_back_to_segment$"
                ),
            ],
            AWAIT_MESSAGE_TEXT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_message_text)
            ],
            AWAIT_DAYS_TO_ADD: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_days_to_add)
            ],
            CONFIRM_ACTION: [
                CallbackQueryHandler(run_mass_action, pattern="^mass_action_confirm$"),
                CallbackQueryHandler(
                    cancel_mass_action, pattern="^mass_action_cancel$"
                ),
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_mass_action)],
        allow_reentry=True,
    )

    promo_conv = ConversationHandler(
        entry_points=[
            MessageHandler(
                filters.TEXT & filters.Regex("^⚙️ Промокоды$"), promo_admin_start
            )
        ],
        states={
            PROMO_MENU: [
                CallbackQueryHandler(promo_add_start, pattern="^promo_add$"),
                CallbackQueryHandler(
                    promo_action_callback, pattern="^promo_(delete|toggle):"
                ),
            ],
            PROMO_AWAIT_CODE: [
                CallbackQueryHandler(
                    cancel_promo_creation, pattern="^promo_creation_cancel$"
                ),
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_promo_code),
            ],
            PROMO_AWAIT_TYPE: [
                CallbackQueryHandler(receive_promo_type, pattern="^promo_type:")
            ],
            PROMO_AWAIT_VALUE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_promo_value)
            ],
            PROMO_AWAIT_SEGMENT: [
                CallbackQueryHandler(
                    receive_promo_segment_choice, pattern="^promo_segment:"
                )
            ],
            PROMO_AWAIT_TARIFFS: [
                CallbackQueryHandler(receive_promo_tariffs, pattern="^promo_tariffs:"),
                CallbackQueryHandler(
                    select_promo_tariff_callback, pattern="^select_promo_tariff:"
                ),
            ],
            PROMO_AWAIT_USES: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_promo_uses)
            ],
            PROMO_AWAIT_USES_PER_USER: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND, receive_promo_uses_per_user
                )
            ],
            PROMO_AWAIT_EXPIRY: [
                CallbackQueryHandler(
                    receive_promo_expiry_choice, pattern="^promo_expiry:"
                ),
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND, receive_promo_expiry_date
                ),
            ],
            PROMO_AWAIT_CONFIRMATION: [
                CallbackQueryHandler(save_new_promo, pattern="^promo_create_confirm$"),
                CallbackQueryHandler(
                    cancel_promo_creation, pattern="^promo_create_cancel$"
                ),
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_admin_conversation)],
        allow_reentry=True,
    )

    revenue_conv = ConversationHandler(
        entry_points=[
            MessageHandler(
                filters.TEXT & filters.Regex("^💰 Доходы$"), show_revenue_menu
            )
        ],
        states={
            SELECT_REVENUE_PERIOD: [
                CallbackQueryHandler(show_revenue_menu, pattern="^rev_period:back$"),
                CallbackQueryHandler(
                    process_revenue_period_choice, pattern="^rev_period:"
                ),
            ],
            AWAIT_CUSTOM_DATE_RANGE: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND, process_custom_date_range
                )
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_admin_conversation)],
    )

    # --- Добавление всех хендлеров ---
    application.add_handler(renewal_conv)
    application.add_handler(promo_input_conv)
    application.add_handler(admin_conv)
    application.add_handler(mass_action_conv)
    application.add_handler(promo_conv)
    application.add_handler(revenue_conv)

    other_handlers = [
        CommandHandler("start", start),
        CommandHandler("admin", admin_panel),
        MessageHandler(
            filters.TEXT & filters.Regex("^🔑 Получить бесплатно$"), get_free_trial
        ),
        MessageHandler(filters.TEXT & filters.Regex("^👤 Профиль$"), show_profile),
        MessageHandler(
            filters.TEXT & filters.Regex("^🔑 Моя подписка$"), show_subscription
        ),
        MessageHandler(filters.TEXT & filters.Regex("^🎁 Бонусы$"), show_bonus_menu),
        MessageHandler(filters.TEXT & filters.Regex("^❓ Поддержка$"), show_support),
        MessageHandler(filters.TEXT & filters.Regex("^📊 Статистика$"), show_stats),
        MessageHandler(
            filters.TEXT & filters.Regex("^🏆 Топ рефоводов$"), show_top_referrers
        ),
        MessageHandler(
            filters.TEXT & filters.Regex("^⬅️ Выход из админки$"), back_to_main_menu
        ),
        CallbackQueryHandler(show_ref_rules_callback, pattern="^ref_rules$"),
        CallbackQueryHandler(key_not_working_callback, pattern="^key_not_working$"),
        CallbackQueryHandler(
            confirm_report_issue_callback, pattern="^confirm_report_issue$"
        ),
        CallbackQueryHandler(
            cancel_report_issue_callback, pattern="^cancel_report_issue$"
        ),
        CallbackQueryHandler(
            show_subscription, pattern="^show_subscription_from_profile$"
        ),
        CallbackQueryHandler(show_bonus_menu, pattern="^show_bonus_menu_from_profile$"),
        CallbackQueryHandler(show_qr_code, pattern="^show_qr:"),
        CallbackQueryHandler(show_instructions_callback, pattern="^show_instructions:"),
        CallbackQueryHandler(show_support, pattern="^show_support_menu$"),
        CallbackQueryHandler(lambda u, c: u.callback_query.answer(), pattern="^noop$"),
        # Этот хендлер должен идти последним
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_unexpected_messages),
    ]
    application.add_handlers(other_handlers)

    # --- Запуск бота ---
    logger.info("Bot is starting...")
    application.run_polling()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        logger.critical(f"Bot failed to start: {e}", exc_info=True)
