import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    environment: str = os.getenv("ENVIRONMENT", "development")
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./attaralii.db")
    jwt_secret: str = os.getenv("JWT_SECRET", "change-me-in-production")
    jwt_exp_minutes: int = int(os.getenv("JWT_EXP_MINUTES", "43200"))
    admin_username: str = os.getenv("ADMIN_USERNAME", "admin")
    admin_password_hash: str = os.getenv("ADMIN_PASSWORD_HASH", "")
    sms_mode: str = os.getenv("SMS_MODE", "demo")
    sms_provider: str = os.getenv("SMS_PROVIDER", "generic")
    sms_api_url: str = os.getenv("SMS_API_URL", "")
    sms_api_token: str = os.getenv("SMS_API_TOKEN", "")
    sms_auth_url: str = os.getenv("SMS_AUTH_URL", "")
    sms_email: str = os.getenv("SMS_EMAIL", "")
    sms_password: str = os.getenv("SMS_PASSWORD", "")
    sms_sender: str = os.getenv("SMS_SENDER", "AttarAlii")
    otp_ttl_minutes: int = int(os.getenv("OTP_TTL_MINUTES", "5"))
    otp_cooldown_seconds: int = int(os.getenv("OTP_COOLDOWN_SECONDS", "60"))
    cors_origins: str = os.getenv("CORS_ORIGINS", "*")

    def validate(self) -> None:
        if self.environment != "production":
            return
        if self.jwt_secret == "change-me-in-production":
            raise RuntimeError("JWT_SECRET must be set in production")
        if not self.admin_password_hash:
            raise RuntimeError("ADMIN_PASSWORD_HASH must be set in production")
        if self.sms_mode != "real":
            raise RuntimeError("SMS_MODE must be real in production")
        if self.sms_provider == "eskiz":
            if not self.sms_auth_url or not self.sms_email or not self.sms_password:
                raise RuntimeError("Eskiz SMS credentials are required")
        elif not self.sms_api_url or not self.sms_api_token:
            raise RuntimeError("SMS_API_URL and SMS_API_TOKEN are required")


settings = Settings()
