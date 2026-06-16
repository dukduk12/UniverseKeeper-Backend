from dataclasses import dataclass


@dataclass
class UserEntity:
    user_id: int
    email: str
    user_name: str
    role: str
