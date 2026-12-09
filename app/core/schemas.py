from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class CamelModel(BaseModel):
    """Base schema for the public API.

    Python code uses snake_case; JSON uses camelCase so the API stays
    compatible with frontend-template-next. Requests accept both spellings and
    FastAPI serializes responses by alias (camelCase).
    """

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
    )


class OkResponse(CamelModel):
    ok: bool = True


class OkMessageResponse(CamelModel):
    ok: bool = True
    message: str


class MessageResponse(CamelModel):
    message: str
