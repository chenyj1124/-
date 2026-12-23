from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class ConversationCreate(BaseModel):
    title: str = Field(default="新会话", max_length=50)


class ConversationUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=50)
    model_id: Optional[str] = Field(default=None, max_length=50)


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    model_id: str
    created_at: datetime
    updated_at: datetime
    last_message_at: Optional[datetime] = None


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str
    role: str
    content: str
    reasoning_content: Optional[str] = None
    model_id: Optional[str] = None
    status: str
    sources: Optional[list] = None
    search_status: Optional[str] = None
    search_notice: Optional[str] = None
    error_code: Optional[str] = None
    created_at: datetime
