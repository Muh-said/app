import httpx

from .config import settings


async def send_sms(phone: str, message: str) -> None:
    if settings.sms_mode == "demo":
        print(f"[SMS DEMO] {phone}: {message}")
        return
    if not settings.sms_api_url or not settings.sms_api_token:
        raise RuntimeError("SMS provider is not configured")
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(
            settings.sms_api_url,
            headers={
                "Authorization": f"Bearer {settings.sms_api_token}",
                "Content-Type": "application/json",
            },
            json={
                "phone": phone,
                "message": message,
                "sender": settings.sms_sender,
            },
        )
        response.raise_for_status()
