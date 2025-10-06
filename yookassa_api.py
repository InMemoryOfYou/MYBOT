# yookassa_api.py

import logging
import uuid
import config
from yookassa import Configuration, Payment

# --- Вот правильный импорт для версии 3.6.0 ---
from yookassa.domain.exceptions import ApiError

# Настройка логгера
logger = logging.getLogger(__name__)

# --- ГЛАВНАЯ НАСТРОЙКА SDK ---
try:
    Configuration.account_id = config.YOOKASSA_SHOP_ID
    Configuration.secret_key = config.YOOKASSA_SECRET_KEY
    logger.info("YooKassa SDK configured successfully.")
except AttributeError:
    logger.critical("YOOKASSA_SHOP_ID or YOOKASSA_SECRET_KEY not found in config.py!")
    raise ValueError("YooKassa configuration is missing from config file.")


def create_payment(
    amount: float, description: str, return_url: str, metadata: dict | None = None
) -> Payment | None:
    """
    Создает платеж в ЮKassa и возвращает объект платежа или None в случае ошибки.
    """
    idempotence_key = str(uuid.uuid4())
    try:
        payment = Payment.create(
            {
                "amount": {"value": f"{amount:.2f}", "currency": "RUB"},
                "confirmation": {"type": "redirect", "return_url": return_url},
                "capture": True,
                "description": description,
                "metadata": metadata if metadata else {},
            },
            idempotence_key,
        )

        logger.info(f"YooKassa payment created with ID: {payment.id}")
        return payment

    except ApiError as e:
        logger.error(f"YooKassa API Error on payment creation: {e.response.body}")
        return None
    except Exception as e:
        logger.error(f"Failed to create YooKassa payment: {e}", exc_info=True)
        return None


def get_payment_status(payment_id: str) -> Payment | None:
    """
    Получает информацию о платеже по его ID.
    Возвращает объект платежа или None в случае ошибки.
    """
    if not payment_id:
        return None

    try:
        payment = Payment.find_one(payment_id)
        logger.info(
            f"Checked status for payment {payment_id}. Current status: {payment.status}"
        )
        return payment

    except ApiError as e:
        if e.response.status_code == 404:
            logger.warning(f"YooKassa payment with ID {payment_id} not found.")
        else:
            logger.error(
                f"YooKassa API Error on getting payment status: {e.response.body}"
            )
        return None
    except Exception as e:
        logger.error(
            f"Failed to get YooKassa payment status for ID {payment_id}: {e}",
            exc_info=True,
        )
        return None
