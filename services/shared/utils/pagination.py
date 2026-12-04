"""Shared pagination utilities for all microservices."""

from __future__ import annotations

from typing import Generic, List, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class PaginationParams:
    """Parsed pagination from query parameters."""
    def __init__(self, page: int = 1, page_size: int = 20):
        self.page = max(1, page)
        self.page_size = min(max(1, page_size), 500)
        self.offset = (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        # analytics-service used .limit, which did not exist: listing health
        # rules and scores returned HTTP 500.
        return self.page_size


class PaginatedResponse(BaseModel, Generic[T]):
    """Generic paginated response wrapper."""
    model_config = ConfigDict(from_attributes=True, arbitrary_types_allowed=True)

    items: List[T]
    total: int
    page: int
    page_size: int
    pages: int

    @classmethod
    def create(cls, items: List[T], total: int, params: PaginationParams) -> "PaginatedResponse[T]":
        pages = (total + params.page_size - 1) // params.page_size
        return cls(items=items, total=total, page=params.page, page_size=params.page_size, pages=pages)
