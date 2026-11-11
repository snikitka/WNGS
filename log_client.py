"""
Клиент для взаимодействия с Log Server
Используется для получения логов пользователей из основного приложения
"""

import requests
from typing import Optional, Dict, List
from datetime import datetime
import os


class LogServerClient:
    """Клиент для работы с Log Server API"""

    def __init__(self, base_url: str = None, api_key: str = None):
        """
        Инициализация клиента

        Args:
            base_url: URL log server (по умолчанию из .env)
            api_key: API ключ для доступа (по умолчанию из .env)
        """
        self.base_url = base_url or os.getenv('LOG_SERVER_URL', 'http://int.lg.wngs.site')
        self.api_key = api_key or os.getenv('LOG_SERVER_API_KEY', '')
        self.timeout = 10  # секунд

    def _make_request(self, method: str, endpoint: str, **kwargs) -> Dict:
        """
        Выполнить HTTP запрос к log server

        Args:
            method: HTTP метод (GET, POST, etc.)
            endpoint: Эндпоинт API (например /api/logs/user/123)
            **kwargs: Дополнительные параметры для requests

        Returns:
            JSON ответ от сервера

        Raises:
            Exception: При ошибке запроса
        """
        url = f"{self.base_url}{endpoint}"
        headers = kwargs.pop('headers', {})
        headers['X-API-Key'] = self.api_key

        try:
            response = requests.request(
                method=method,
                url=url,
                headers=headers,
                timeout=self.timeout,
                **kwargs
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            print(f"Error connecting to log server: {e}")
            return None

    def get_user_logs(
        self,
        user_identifier: str,
        limit: int = 100,
        offset: int = 0
    ) -> Optional[Dict]:
        """
        Получить все логи пользователя

        Args:
            user_identifier: ID пользователя или UID
            limit: Количество записей (макс 1000)
            offset: Смещение для пагинации

        Returns:
            {
                "user_identifier": "123",
                "logs": [...],
                "total": 500,
                "count": 100,
                "offset": 0,
                "limit": 100
            }
        """
        endpoint = f"/api/logs/user/{user_identifier}"
        params = {'limit': limit, 'offset': offset}

        return self._make_request('GET', endpoint, params=params)

    def get_user_login_history(
        self,
        user_identifier: str,
        limit: int = 50,
        offset: int = 0
    ) -> Optional[Dict]:
        """
        Получить историю входов пользователя

        Args:
            user_identifier: ID пользователя или UID
            limit: Количество записей (макс 500)
            offset: Смещение для пагинации

        Returns:
            {
                "user_identifier": "123",
                "login_history": [
                    {
                        "id": 1,
                        "timestamp": "2026-04-28T12:00:00",
                        "action_type": "LOGIN",
                        "action_details": "Успешный вход",
                        "ip_address": "192.168.1.1",
                        "user_agent": "Mozilla/5.0...",
                        "success": true,
                        "device_info": {
                            "browser": "Chrome",
                            "os": "Windows 10/11",
                            "device": "Desktop",
                            "raw": "Mozilla/5.0..."
                        }
                    }
                ],
                "total": 50,
                "count": 50,
                "offset": 0,
                "limit": 50
            }
        """
        endpoint = f"/api/logs/user/{user_identifier}/login-history"
        params = {'limit': limit, 'offset': offset}

        return self._make_request('GET', endpoint, params=params)

    def send_log_batch(self, logs: List[Dict], source: str) -> Optional[Dict]:
        """
        Отправить батч логов на сервер

        Args:
            logs: Список логов для отправки
            source: Источник логов (например "wings-adp-prod")

        Returns:
            {
                "status": "success",
                "count": 10,
                "source": "wings-adp-prod",
                "message": "Received and saved 10 logs"
            }
        """
        endpoint = "/api/logs/batch"
        payload = {
            "logs": logs,
            "source": source,
            "batch_timestamp": datetime.utcnow().isoformat() + "Z",
            "count": len(logs)
        }

        return self._make_request('POST', endpoint, json=payload)

    def send_login_notification(
        self,
        telegram_chat_id: str,
        user_name: str,
        user_id: int = None,
        uid: str = None,
        ip_address: str = None,
        device_info: Dict = None,
        timestamp: str = None
    ) -> Optional[Dict]:
        """
        Отправить уведомление о входе в Telegram

        Args:
            telegram_chat_id: ID чата Telegram пользователя
            user_name: Имя пользователя
            user_id: ID пользователя (опционально)
            uid: UID пользователя (опционально)
            ip_address: IP адрес (опционально)
            device_info: Информация об устройстве (опционально)
            timestamp: Время входа (опционально)

        Returns:
            {
                "success": true,
                "message": "Login notification sent successfully",
                "telegram_response": {...}
            }
        """
        endpoint = "/api/notifications/login"
        payload = {
            "telegram_chat_id": telegram_chat_id,
            "user_name": user_name
        }

        if user_id:
            payload["user_id"] = user_id
        if uid:
            payload["uid"] = uid
        if ip_address:
            payload["ip_address"] = ip_address
        if device_info:
            payload["device_info"] = device_info
        if timestamp:
            payload["timestamp"] = timestamp

        return self._make_request('POST', endpoint, json=payload)


# Глобальный экземпляр клиента
log_client = LogServerClient()


def get_user_login_history(user_id: int = None, uid: str = None, limit: int = 50) -> List[Dict]:
    """
    Удобная функция для получения истории входов пользователя

    Args:
        user_id: ID пользователя (приоритет)
        uid: UID пользователя (если user_id не указан)
        limit: Количество записей

    Returns:
        Список входов с информацией о времени, IP, устройстве
    """
    if not user_id and not uid:
        return []

    identifier = str(user_id) if user_id else uid

    try:
        result = log_client.get_user_login_history(identifier, limit=limit)
        if result and 'login_history' in result:
            return result['login_history']
    except Exception as e:
        print(f"Error fetching login history: {e}")

    return []


def get_user_all_logs(user_id: int = None, uid: str = None, limit: int = 100) -> List[Dict]:
    """
    Удобная функция для получения всех логов пользователя

    Args:
        user_id: ID пользователя (приоритет)
        uid: UID пользователя (если user_id не указан)
        limit: Количество записей

    Returns:
        Список всех логов пользователя
    """
    if not user_id and not uid:
        return []

    identifier = str(user_id) if user_id else uid

    try:
        result = log_client.get_user_logs(identifier, limit=limit)
        if result and 'logs' in result:
            return result['logs']
    except Exception as e:
        print(f"Error fetching user logs: {e}")

    return []


def send_login_notification(
    telegram_chat_id: str,
    user_name: str,
    user_id: int = None,
    uid: str = None,
    ip_address: str = None,
    user_agent: str = None
) -> bool:
    """
    Отправить уведомление о входе в Telegram

    Args:
        telegram_chat_id: ID чата Telegram пользователя
        user_name: Имя пользователя
        user_id: ID пользователя (опционально)
        uid: UID пользователя (опционально)
        ip_address: IP адрес (опционально)
        user_agent: User-Agent браузера (опционально)

    Returns:
        True если уведомление отправлено успешно, False иначе
    """
    try:
        # Парсим User-Agent для получения информации об устройстве
        device_info = None
        if user_agent:
            device_info = parse_user_agent_simple(user_agent)

        # Формируем timestamp
        timestamp = datetime.utcnow().strftime("%d.%m.%Y %H:%M:%S")

        result = log_client.send_login_notification(
            telegram_chat_id=telegram_chat_id,
            user_name=user_name,
            user_id=user_id,
            uid=uid,
            ip_address=ip_address,
            device_info=device_info,
            timestamp=timestamp
        )

        return result and result.get('success', False)
    except Exception as e:
        print(f"Error sending login notification: {e}")
        return False


def parse_user_agent_simple(user_agent: str) -> Dict[str, str]:
    """
    Простой парсер User-Agent для определения браузера, ОС и устройства

    Args:
        user_agent: Строка User-Agent

    Returns:
        Dict с ключами: browser, os, device
    """
    if not user_agent:
        return {"browser": "Unknown", "os": "Unknown", "device": "Desktop"}

    ua_lower = user_agent.lower()

    # Определяем браузер
    browser = "Unknown"
    if "edg" in ua_lower:
        browser = "Edge"
    elif "chrome" in ua_lower and "safari" in ua_lower:
        browser = "Chrome"
    elif "firefox" in ua_lower:
        browser = "Firefox"
    elif "safari" in ua_lower and "chrome" not in ua_lower:
        browser = "Safari"
    elif "opera" in ua_lower or "opr" in ua_lower:
        browser = "Opera"

    # Определяем ОС
    os_name = "Unknown"
    if "windows nt 10.0" in ua_lower:
        os_name = "Windows 10/11"
    elif "windows nt 6.3" in ua_lower:
        os_name = "Windows 8.1"
    elif "windows nt 6.2" in ua_lower:
        os_name = "Windows 8"
    elif "windows nt 6.1" in ua_lower:
        os_name = "Windows 7"
    elif "windows" in ua_lower:
        os_name = "Windows"
    elif "mac os x" in ua_lower or "macos" in ua_lower:
        os_name = "macOS"
    elif "iphone" in ua_lower:
        os_name = "iOS"
    elif "ipad" in ua_lower:
        os_name = "iPadOS"
    elif "android" in ua_lower:
        os_name = "Android"
    elif "linux" in ua_lower:
        os_name = "Linux"

    # Определяем тип устройства
    device = "Desktop"
    if "mobile" in ua_lower or "iphone" in ua_lower or "android" in ua_lower:
        device = "Mobile"
    elif "tablet" in ua_lower or "ipad" in ua_lower:
        device = "Tablet"

    return {
        "browser": browser,
        "os": os_name,
        "device": device
    }

