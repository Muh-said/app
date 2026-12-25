import httpx

from .config import settings


async def _eskiz_token(client: httpx.AsyncClient) -> str:
    response = await client.post(
        settings.sms_auth_url,
        data={"email": settings.sms_email, "password": settings.sms_password},
    )
    response.raise_for_status()
    payload = response.json()
    token = payload.get("data", {}).get("token")
    if not token:
        raise RuntimeError("Eskiz authentication did not return a token")
    return token


async def send_sms(phone: str, message: str) -> None:
    if settings.sms_mode == "demo":
        print(f"[SMS DEMO] {phone}: {message}")
        return
    async with httpx.AsyncClient(timeout=15) as client:
        if settings.sms_provider == "eskiz":
            token = await _eskiz_token(client)
            response = await client.post(
                settings.sms_api_url,
                headers={"Authorization": f"Bearer {token}"},
                data={
                    "mobile_phone": phone.lstrip("+"),
                    "message": message,
                    "from": settings.sms_sender,
                },
            )
        else:
            if not settings.sms_api_url or not settings.sms_api_token:
                raise RuntimeError("SMS provider is not configured")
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
