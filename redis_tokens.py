import uuid
from redis_client import redis_client

PREFIX = "otp"

def create_one_time_token(user_id: int, purpose: str, ttl: int = 300) -> str:
    """
    purpose: reset_password | email_verify | telegram_auth | etc
    """
    token = str(uuid.uuid4())
    key = f"{PREFIX}:{purpose}:{token}"
    redis_client.setex(key, ttl, user_id)
    return token

def consume_one_time_token(token: str, purpose: str):
    key = f"{PREFIX}:{purpose}:{token}"
    user_id = redis_client.get(key)
    if not user_id:
        return None

    redis_client.delete(key)
    return int(user_id)
