# crypto_api.py

import requests
import logging
import config

# ВАЖНО: Убедитесь, что для боевого режима вы используете основной URL, а не testnet
API_URL = "https://pay.crypt.bot/api/"  # Боевой URL
# API_URL = "https://testnet-pay.crypt.bot/api/"  # Тестовый URL

logger = logging.getLogger(__name__)

# Заголовки для всех запросов
headers = {"Crypto-Pay-API-Token": config.CRYPTO_PAY_TOKEN}


def get_exchange_rate(from_currency: str, to_currency: str) -> float | None:
    """Получает актуальный курс обмена валют."""
    try:
        response = requests.get(
            API_URL + "getExchangeRates", headers=headers, timeout=10
        )
        response.raise_for_status()  # Проверка на HTTP ошибки
        data = response.json()
        if data.get("ok"):
            rates = data["result"]
            for rate in rates:
                if rate["source"] == from_currency and rate["target"] == to_currency:
                    return float(rate["rate"])
        logger.warning(
            f"Could not find rate for {from_currency}->{to_currency}. API Response: {data}"
        )
        return None
    except requests.RequestException as e:
        logger.error(f"Failed to get exchange rates: {e}")
        return None


def create_invoice(amount: float, asset: str, payload: str):
    """Создает счет в Crypto Pay."""
    params = {
        "asset": asset,
        "amount": f"{amount:.8f}",  # Отправляем сумму как строку для точности
        "payload": payload,
        "expires_in": 3600,  # Инвойс действителен 1 час
    }
    try:
        response = requests.post(
            API_URL + "createInvoice", headers=headers, json=params, timeout=10
        )
        response.raise_for_status()  # Проверка на HTTP ошибки
        data = response.json()
        if data.get("ok"):
            logger.info(f"Invoice created successfully: {data['result']['invoice_id']}")
            return data["result"]

        logger.error(
            f"Error from CryptoPay API on invoice creation: {data.get('error')}"
        )
        return None
    except requests.RequestException as e:
        logger.error(f"Request failed while creating invoice: {e}")
        return None


def delete_invoice(invoice_id: int) -> bool:
    """
    Удаляет неоплаченный инвойс в CryptoPay.
    Возвращает True в случае успеха или если инвойс уже неактивен.
    """
    params = {"invoice_id": invoice_id}
    try:
        # --- ИЗМЕНЕНИЕ ЗДЕСЬ: используем requests.post вместо session.post ---
        response = requests.post(
            API_URL + "deleteInvoice", headers=headers, params=params, timeout=10
        )
        # ------------------------------------------------------------------
        response.raise_for_status()  # Проверка на HTTP ошибки
        data = response.json()

        if data.get("ok"):
            logger.info(f"Successfully deleted invoice {invoice_id}")
            return True
        else:
            # Ошибки, которые для нас означают, что инвойс уже не нужно удалять
            error_code = data.get("error", {}).get("code")
            if error_code in [
                400,
                404,
            ]:  # Bad Request (уже оплачен) или Not Found (уже удален/истек)
                logger.warning(
                    f"Could not delete invoice {invoice_id}, it was likely already paid, deleted or expired."
                )
                return True  # Считаем успехом, так как наша цель достигнута

            logger.error(f"Failed to delete invoice {invoice_id}: {data.get('error')}")
            return False

    except requests.RequestException as e:
        logger.error(f"Request failed while deleting invoice {invoice_id}: {e}")
        return False


def get_invoices(invoice_ids: str):
    """Проверяет статус одного или нескольких счетов по их ID."""
    params = {"invoice_ids": invoice_ids}
    try:
        response = requests.get(
            API_URL + "getInvoices", headers=headers, params=params, timeout=10
        )
        response.raise_for_status()
        data = response.json()
        if data.get("ok"):
            return data["result"]["items"]

        logger.warning(f"Could not get invoices. API Response: {data.get('error')}")
        return None
    except requests.RequestException as e:
        logger.error(f"Failed to get invoices: {e}")
        return None
