from pydantic import BaseModel, EmailStr, ConfigDict, Field

class UserBase(BaseModel):
    email: EmailStr

class UserLogin(UserBase):
    password: str = Field(max_length=1024)

class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=1024)

class UserOut(UserBase):
    id: int

    model_config = ConfigDict(from_attributes=True)

class Token(BaseModel):
    access_token: str
    token_type: str
