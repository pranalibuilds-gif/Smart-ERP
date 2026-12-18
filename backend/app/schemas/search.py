from uuid import UUID

from pydantic import BaseModel


class SearchResult(BaseModel):
    entity_type: str
    id: UUID
    title: str
    subtitle: str | None
    route: str
