from pydantic import BaseModel, EmailStr


class SignupRequest(BaseModel):
    email: EmailStr
    password: str
    user_name: str
    code: str


class UserUpdateRequest(BaseModel):
    user_name: str


class UserResponse(BaseModel):
    user_id: int
    email: str
    user_name: str
    role: str

    model_config = {"from_attributes": True}
