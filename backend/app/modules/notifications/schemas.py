from ...schemas.common import ApiModel


class NotificationOut(ApiModel):
    id: int
    user_id: int
    category: str
    title: str
    body: str | None
    link: str | None
    read_at: str | None
    at: str


class NotificationList(ApiModel):
    unread: int
    items: list[NotificationOut]


class NotificationPage(NotificationList):
    total: int
    page: int
    page_size: int
