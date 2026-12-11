from pydantic import BaseModel, EmailStr, StrictBool, field_validator, model_validator

from app.schemas.user import UserRead


class RegisterRequest(BaseModel):
    email: EmailStr
    login: str
    password: str
    password_confirmation: str
    personal_data_consent: StrictBool

    @field_validator("personal_data_consent")
    @classmethod
    def consent_must_be_given(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Необходимо дать согласие на обработку персональных данных")
        return value

    @field_validator("login")
    @classmethod
    def login_must_be_reasonable(cls, value: str) -> str:
        value = value.strip()
        if not (3 <= len(value) <= 50):
            raise ValueError("Логин должен содержать от 3 до 50 символов")
        return value

    @field_validator("password")
    @classmethod
    def password_must_be_strong_enough(cls, value: str) -> str:
        if len(value) < 8:
            raise ValueError("Пароль должен содержать не менее 8 символов")
        return value

    @model_validator(mode="after")
    def passwords_must_match(self) -> "RegisterRequest":
        if self.password != self.password_confirmation:
            raise ValueError("Пароли не совпадают")
        return self


class RegisterResponse(BaseModel):
    message: str = (
        "Регистрация отправлена на подтверждение администратора. Ожидайте подтверждения."
    )


class LoginRequest(BaseModel):
    login: str
    password: str


class MeResponse(UserRead):
    pass
