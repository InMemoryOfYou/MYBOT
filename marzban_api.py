# marzban_api.py (Полная исправленная версия)
import logging
import requests
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


class MarzbanAPI:
    def __init__(self, base_url, username, password):
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.session = requests.Session()
        # Устанавливаем заголовки по умолчанию для JSON
        self.session.headers.update(
            {"Accept": "application/json", "Content-Type": "application/json"}
        )
        self._login()

    def _login(self):
        login_url = f"{self.base_url}/api/admin/token"
        try:
            # ИСПРАВЛЕНО: для запроса токена нужен другой Content-Type
            headers = {"Content-Type": "application/x-www-form-urlencoded"}
            # ИСПОЛЬЗУЕМ requests.post напрямую, чтобы не смешивать сессии
            response = requests.post(
                login_url,
                data={"username": self.username, "password": self.password},
                headers=headers,
            )
            response.raise_for_status()
            access_token = response.json()["access_token"]
            # Обновляем заголовок авторизации в нашей сессии
            self.session.headers.update({"Authorization": f"Bearer {access_token}"})
            logger.info("Successfully logged into Marzban API.")
            return True
        except requests.exceptions.RequestException as e:
            error_text = e.response.text if hasattr(e.response, "text") else str(e)
            logger.critical(f"Failed to login to Marzban API: {error_text}")
            raise ConnectionError("Could not log in to Marzban API.") from e

    def _request(self, method, path, **kwargs):
        url = f"{self.base_url}{path}"
        try:
            response = self.session.request(method, url, **kwargs)

            # ИСПРАВЛЕНО: Добавлена логика перелогина, если токен истек
            if response.status_code == 401:
                logger.warning("Token expired or invalid. Attempting to re-login.")
                if self._login():
                    # Повторяем запрос с новым токеном
                    response = self.session.request(method, url, **kwargs)

            # Если ответ все равно не ОК, логируем ошибку
            if not response.ok:
                logger.error(
                    f"Marzban API Error for {method} {path}: {response.status_code} - {response.text}"
                )

            # Превращаем неудачные статусы в исключения Python
            response.raise_for_status()

            # ИСПРАВЛЕНО: Успешный DELETE часто возвращает 204 No Content
            if response.status_code == 204 or not response.content:
                return {"success": True, "detail": "Operation successful."}

            return response.json()
        except requests.exceptions.RequestException as e:
            logger.error(f"Marzban API request to {path} failed: {e}")
            return None

    def get_user(self, username: str):
        return self._request("GET", f"/api/user/{username}")

    def add_user(self, username: str, expire_days: int, data_limit_gb: int):
        expire_timestamp = 0
        if expire_days > 0:
            expire_timestamp = int(
                (datetime.now() + timedelta(days=expire_days)).timestamp()
            )

        data_limit_bytes = (
            data_limit_gb * 1024 * 1024 * 1024 if data_limit_gb > 0 else 0
        )

        # Это название должно ТОЧНО совпадать с тегом в вашей панели!
        inbounds_payload = {"vless": ["VLESS TCP REALITY"]}

        payload = {
            "username": username,
            "proxies": {
                "vless": {
                    # --- ВОТ ИСПРАВЛЕНИЕ: ЯВНО УКАЗЫВАЕМ FLOW ---
                    "flow": "xtls-rprx-vision"
                }
            },
            "inbounds": inbounds_payload,
            "expire": expire_timestamp,
            "data_limit": data_limit_bytes,
            "data_limit_reset_strategy": "no_reset",
            "status": "active",
        }

        logger.info(f"Sending payload to create user '{username}': {payload}")
        return self._request("POST", "/api/user", json=payload)

    def modify_user(self, username: str, **kwargs):
        """
        ИСПРАВЛЕНО: Корректно изменяет пользователя.
        Принимает только те параметры, которые нужно поменять.
        """
        payload = kwargs.copy()

        if "expire" in payload and isinstance(payload["expire"], datetime):
            payload["expire"] = int(payload["expire"].timestamp())

        # НЕ НУЖНО ничего удалять. API сам разберет, что менять.
        # Отправляем только переданные в kwargs поля.
        logger.info(f"Modifying user {username} with payload: {payload}")
        return self._request("PUT", f"/api/user/{username}", json=payload)

    def delete_user(self, username: str):
        return self._request("DELETE", f"/api/user/{username}")

    def get_system_stats(self):
        return self._request("GET", "/api/system")

    # ИСПРАВЛЕНО: Реализована правильная функция сброса трафика.
    def reset_user_data_usage(self, username: str):
        """
        Сбрасывает статистику трафика для указанного пользователя.
        """
        logger.info(f"Resetting data usage for user {username}")
        # Эндпоинт для сброса - POST-запрос без тела.
        return self._request("POST", f"/api/user/{username}/reset")
