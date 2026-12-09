"""Optional pagination for list endpoints that historically returned plain arrays.

Without ``page`` the endpoint keeps its original response shape but never returns more than its server-side
cap. With ``page`` it returns ``{items, total, page, page_size, total_pages}`` (page_size capped at MAX_PAGE_SIZE)."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

MAX_PAGE_SIZE = 200
DEFAULT_PAGE_SIZE = 50
PAGE_SIZES = (25, 50, 100)


class PageParams:
    def __init__(self, page: int | None, page_size: int | None, cap: int):
        self.paged = page is not None
        self.page = max(1, page or 1)
        self.page_size = max(1, min(MAX_PAGE_SIZE, page_size or DEFAULT_PAGE_SIZE))
        self.cap = cap

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size if self.paged else 0

    @property
    def limit(self) -> int:
        return self.page_size if self.paged else self.cap


def count(db: Session, stmt) -> int:
    return db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0


def fetch(db: Session, stmt, p: PageParams) -> tuple[list, int | None]:
    """Run `stmt` (an ORM select of one entity) for this page. Returns (objects, total or None when unpaged)."""
    total = count(db, stmt) if p.paged else None
    return list(db.scalars(stmt.offset(p.offset).limit(p.limit))), total


def total_pages(total: int, page_size: int) -> int:
    return max(1, -(-total // page_size)) if page_size else 1


def envelope(items: list, total: int, p: PageParams, **extra) -> dict:
    """Standard page envelope (see docs/PAGINATION_STANDARD.md). A page past the end returns no items, never an error."""
    return {**extra, "items": items, "total": total, "page": p.page, "page_size": p.page_size,
            "total_pages": total_pages(total, p.page_size)}
