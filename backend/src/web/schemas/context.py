from typing import Literal

from src.web.schemas.base import BaseSchemaModel


class InputContext(BaseSchemaModel):
    input_type: Literal["text", "audio", "video", "image", "link"]

    user_query: str | None = None
    extracted_text: str | None = None
    media_context: str | None = None