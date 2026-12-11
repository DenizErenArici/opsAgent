"""Skills: ajanın iş yapma prosedürleri (makaleler = bilgi, skills = nasıl yapılır).

Aşamalı yükleme: model her turda sadece ad + açıklamayı görür (load_skill aracının
açıklamasında); tam metni gerekince load_skill ile ister. Prosedür sayısı artsa da
her isteğin bağlamı şişmez.

Dosya biçimi (skills/<ad>.md, kullanıcı kararıyla git dışında):
    ---
    name: iade-inceleme
    description: Tek satır: ne zaman kullanılır
    ---
    Prosedür metni...
Klasör yoksa ajan prosedürsüz çalışır (load_skill aracı hiç eklenmez).
"""
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger("opsagent.agent")

ROOT = Path(__file__).resolve().parent.parent.parent
NAME = re.compile(r"^[a-z0-9-]{1,64}$")  # dosya yolu karakteri yok: ../ ile dışarı çıkılamaz


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    body: str


def skills_dir() -> Path:
    return Path(os.environ.get("SKILLS_DIR", ROOT / "skills"))


def _parse(path: Path) -> Skill | None:
    text = path.read_text(encoding="utf-8")
    parts = text.split("---", 2)
    if not text.startswith("---") or len(parts) < 3:
        return None
    meta = dict(line.split(":", 1) for line in parts[1].strip().splitlines() if ":" in line)
    meta = {k.strip(): v.strip() for k, v in meta.items()}
    if meta.get("name") != path.stem or not meta.get("description"):
        return None
    return Skill(path.stem, meta["description"], parts[2].strip())


def load_all() -> dict[str, Skill]:
    """Geçerli prosedürler (ad sırasıyla). Bozuk dosya atlanır ve loglanır, ajanı düşürmez."""
    d = skills_dir()
    if not d.is_dir():
        return {}
    found = {}
    for path in sorted(d.glob("*.md")):
        skill = _parse(path) if NAME.match(path.stem) else None
        if skill is None:
            logger.warning("skill atlandı (ad ya da başlık geçersiz): %s", path.name)
            continue
        found[skill.name] = skill
    return found
