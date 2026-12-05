"""Plan işlemleri. Panel ve ajan aracı (list_plans) burayı çağırır."""
from sqlalchemy.orm import Session

from app.models.tables import Plan
from app.repositories import plans as repo


def list_plans(s: Session) -> list[Plan]:
    return repo.list_plans(s)
