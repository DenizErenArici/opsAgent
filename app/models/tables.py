"""Veritabanı tabloları (SQLAlchemy 2.0). Migration'lar bu dosyadan üretilir."""
import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column, relationship
from sqlalchemy.types import DateTime

from .enums import (
    ActionStatus,
    ArticleKind,
    ArticleSource,
    ArticleStatus,
    DeliveryStatus,
    JobStatus,
    McpAuth,
    MessageKind,
    OutboxKind,
    Priority,
    Role,
    RunStatus,
    StepType,
    SubmissionStatus,
    TicketCategory,
    TenantKind,
    TicketChannel,
    TicketStatus,
)


def enum_col(enum_cls: type[StrEnum]) -> Enum:
    """Postgres'in kendi ENUM tipi yerine VARCHAR + CHECK kısıtı.

    Neden: yeni bir değer eklemek (örn. yeni kategori) native ENUM'da
    ALTER TYPE gerektirir ve migration'da sorun çıkarır; CHECK'i değiştirmek kolay.
    """
    return Enum(
        enum_cls,
        native_enum=False,
        create_constraint=True,  # listede olmayan değeri veritabanı da reddetsin
        length=32,
        name=f"ck_{enum_cls.__name__.lower()}",
        values_callable=lambda e: [m.value for m in e],
    )


class Base(DeclarativeBase):
    pass


# ---------- Kiracılar (Aşama 1a, DECISIONS #40) ----------

# Kiracı kimliği oturum ayarından gelir (app/core/tenancy.py::set_tenant). Ayar yoksa NULL -> NOT NULL
# hatası: kiracısız kayıt sessizce yanlış kiracıya yazılamaz. RLS politikası aynı ifadeyi okur.
TENANT_DEFAULT = text("NULLIF(current_setting('app.tenant_id', true), '')::int")


class Tenant(Base):
    """Platform tablosu (RLS yok): uygulama rolü sadece okur."""
    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)  # ajanın prompt'una giren "şirket ne yapar"
    kind: Mapped[TenantKind] = mapped_column(enum_col(TenantKind), default=TenantKind.SEED, server_default="SEED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TenantScoped:
    """Kiracıya ait tablo: tenant_id + RLS politikası (migration a1b2c3d4e5f6) + ORM filtresi
    (app/core/tenancy.py). Python tarafı tenant_id'yi hiç yazmaz; veritabanı oturum ayarından doldurur."""

    @declared_attr
    def tenant_id(cls) -> Mapped[int]:
        return mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), server_default=TENANT_DEFAULT)


def created_at_col() -> Mapped[datetime]:
    # server_default: zamanı Python değil veritabanı yazar; tüm kayıtlar aynı saatten gelir.
    return mapped_column(DateTime(timezone=True), server_default=func.now())


# ---------- Planlar ve müşteriler ----------

class Plan(TenantScoped, Base):
    __tablename__ = "plans"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32))  # STARTER / PRO / ENTERPRISE (kiracı içinde tek)
    name: Mapped[str] = mapped_column(String(64))
    monthly_price: Mapped[Decimal] = mapped_column(Numeric(10, 2))  # para = float değil Decimal
    invoice_limit: Mapped[int | None]  # None = sınırsız
    user_limit: Mapped[int | None]  # None = sınırsız
    perks: Mapped[str] = mapped_column(Text)

    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_plans_tenant_code"),)


class Customer(TenantScoped, Base):
    """Bir müşteri = kiracının ürününü kullanan bir işletme. İletişim alanları PII'dir."""
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_name: Mapped[str] = mapped_column(String(200))
    contact_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(200))  # kiracı içinde tek: iki şirketin müşterisi aynı kişi olabilir
    phone: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = created_at_col()

    subscriptions: Mapped[list["Subscription"]] = relationship(back_populates="customer")

    __table_args__ = (UniqueConstraint("tenant_id", "email", name="uq_customers_tenant_email"),)


class Subscription(TenantScoped, Base):
    """Plan geçmişi. Plan değişince eski satır kapanır (ended_at), yeni satır açılır.

    Böylece 'kim, ne zaman, neden değiştirdi' bilgisi silinmez (case §3.2).
    Güncel plan = ended_at IS NULL olan satır.
    """
    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    changed_by: Mapped[str | None] = mapped_column(String(100))  # ilk abonelikte boş
    change_reason: Mapped[str | None] = mapped_column(Text)

    customer: Mapped[Customer] = relationship(back_populates="subscriptions")
    plan: Mapped[Plan] = relationship()

    __table_args__ = (
        # Bir müşterinin aynı anda tek aktif aboneliği olabilir. Kısmi (partial) unique index:
        # kural sadece ended_at IS NULL satırlara uygulanır; geçmiş satırlar serbest.
        Index("uq_subscriptions_active", "tenant_id", "customer_id", unique=True,
              postgresql_where=text("ended_at IS NULL")),
    )


# ---------- Destek talepleri ----------

class Ticket(TenantScoped, Base):
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Postgres foreign key kolonlarına otomatik index koymaz; join için elle koyuyoruz.
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)  # GÜVENİLMEYEN VERİ: talimat değil, içerik
    category: Mapped[TicketCategory] = mapped_column(enum_col(TicketCategory))
    priority: Mapped[Priority] = mapped_column(enum_col(Priority))
    status: Mapped[TicketStatus] = mapped_column(
        enum_col(TicketStatus), default=TicketStatus.OPEN)
    created_at: Mapped[datetime] = created_at_col()
    channel: Mapped[TicketChannel] = mapped_column(enum_col(TicketChannel), default=TicketChannel.SEED,
                                                   server_default="SEED")
    # Müşterinin takip bağlantısındaki anahtarın SHA-256'sı (Aşama 5b); anahtarın kendisi saklanmaz.
    access_hash: Mapped[str | None] = mapped_column(String(64))
    # Gelen mailin Message-ID başlığı: aynı mail ikinci talep açmaz.
    mail_message_id: Mapped[str | None] = mapped_column(String(300))

    customer: Mapped[Customer] = relationship()  # sadece Python tarafı; şema değişmez
    messages: Mapped[list["TicketMessage"]] = relationship(
        back_populates="ticket", order_by="TicketMessage.created_at")

    __table_args__ = (
        # En sık sorgu: "açık ödeme talepleri" -> status + category birlikte filtrelenir.
        # Kiracı her index'in ilk kolonu: her sorgu tek kiracıda (RLS + ORM filtresi).
        Index("ix_tickets_status_category", "tenant_id", "status", "category"),
        # "Bu hafta açılanlar" -> tarih aralığı.
        Index("ix_tickets_created_at", "tenant_id", "created_at"),
        Index("ix_tickets_customer_id", "tenant_id", "customer_id"),
        Index("uq_tickets_access_hash", "tenant_id", "access_hash", unique=True,
              postgresql_where=text("access_hash IS NOT NULL")),
        Index("uq_tickets_mail_message_id", "tenant_id", "mail_message_id", unique=True,
              postgresql_where=text("mail_message_id IS NOT NULL")),
    )


class TicketMessage(TenantScoped, Base):
    """Talebin mesaj geçmişi, iç notları ve cevap taslakları tek tabloda; türü kind söyler."""
    __tablename__ = "ticket_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"))
    kind: Mapped[MessageKind] = mapped_column(enum_col(MessageKind))
    author: Mapped[str] = mapped_column(String(100))
    body: Mapped[str] = mapped_column(Text)
    # Denetleyen ajanın kararı (app/agent/supervisor.py); sadece ajan taslaklarında dolu.
    review: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created_at_col()

    ticket: Mapped[Ticket] = relationship(back_populates="messages")

    __table_args__ = (Index("ix_ticket_messages_ticket_id", "tenant_id", "ticket_id"),)


# ---------- Yardım merkezi ----------

class Article(TenantScoped, Base):
    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(100))  # kaynak gösterirken kullanılır; kiracı içinde tek
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    kind: Mapped[ArticleKind] = mapped_column(enum_col(ArticleKind))
    status: Mapped[ArticleStatus] = mapped_column(
        enum_col(ArticleStatus), default=ArticleStatus.DRAFT)
    source: Mapped[ArticleSource] = mapped_column(enum_col(ArticleSource), default=ArticleSource.MANUAL)
    source_url: Mapped[str | None] = mapped_column(String(1000))  # taranan sayfanın adresi
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (UniqueConstraint("tenant_id", "slug", name="uq_articles_tenant_slug"),
                      Index("uq_articles_source_url", "tenant_id", "source_url", unique=True,
                            postgresql_where=text("source_url IS NOT NULL")))


class DocChunk(TenantScoped, Base):
    """Makale parçası + vektörü (RAG). Sadece yayındaki makaleler indekslenir.
    Boyut 1024 = Qwen3-Embedding-0.6B; model değişirse yeni migration gerekir."""
    __tablename__ = "doc_chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"))
    chunk_no: Mapped[int]  # 1'den başlar; kaynakta "§chunk_no" olarak görünür
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(1024))
    # Tam metin (başlık + parça, 'turkish' kök bulucu). Hibrit aramanın kelime ayağı; GIN index.
    tsv: Mapped[str | None] = mapped_column(TSVECTOR)
    # Bütünlük: vektörü üreten model (sorgu modeli farklıysa arama reddeder) ve indekslenen
    # makale metninin özeti (makale sonra değiştiyse parça bayat: docs.search güncel metni verir).
    embedder: Mapped[str] = mapped_column(String(100))
    source_md5: Mapped[str] = mapped_column(String(32))

    __table_args__ = (UniqueConstraint("article_id", "chunk_no"),
                      Index("ix_doc_chunks_tsv", "tsv", postgresql_using="gin"),
                      Index("ix_doc_chunks_tenant_embedder", "tenant_id", "embedder"))


# ---------- Ajan ----------

class AgentRun(TenantScoped, Base):
    """Ajanın bir çalışması: bir soru, bir cevap, arada adımlar."""
    __tablename__ = "agent_runs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    question: Mapped[str] = mapped_column(Text)  # maskelenmiş hali
    # Etiket -> gerçek değer (PII). Sadece worker okur: modele, loga, panele gitmez.
    # Maskelemenin amacı modeli korumak; veritabanı zaten müşteri verisini tutuyor.
    # İstisna: vazgeçip düzenleyen kişiye kendi yazdığı metin geri döner (agent_runs.original_question).
    pii_map: Mapped[dict | None] = mapped_column(JSONB)
    model: Mapped[str] = mapped_column(String(200))  # mock / gemini-... (eval karşılaştırması)
    status: Mapped[RunStatus] = mapped_column(enum_col(RunStatus), default=RunStatus.RUNNING)
    answer: Mapped[str | None] = mapped_column(Text)
    # Başarısızlığın sabit kodu (MAX_STEPS, MODEL_ERROR, EMPTY_ANSWER, INTERNAL_ERROR, WORKER_FAILED).
    failure_code: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = created_at_col()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Kim başlattı (Aşama 1c): e-posta ya da "api:<ad>"; user_id API anahtarında boş.
    started_by: Mapped[str | None] = mapped_column(String(100))
    started_by_user_id: Mapped[int | None] = mapped_column()
    # Görev bir talep için başladıysa (widget, talep sayfası): yazma araçları sadece bu talebe yazar.
    target_ticket_id: Mapped[int | None] = mapped_column(ForeignKey("tickets.id", ondelete="SET NULL"))
    # Aynı mesajdaki ayrı istekler (app/rag/decompose.py): [{"no", "text" (maskeli), "refs"}]; tek istekte NULL.
    requests: Mapped[list | None] = mapped_column(JSONB)

    steps: Mapped[list["AgentStep"]] = relationship(order_by="AgentStep.step_no")

    __table_args__ = (Index("ix_agent_runs_created_at", "tenant_id", "created_at"),  # son run'lar
                      Index("ix_agent_runs_starter", "tenant_id", "started_by_user_id", "created_at"))


class PendingAction(TenantScoped, Base):
    """Ajanın önerdiği, insan onayı bekleyen yazma işlemi. Onaysız hiçbir kayıt değişmez."""
    __tablename__ = "pending_actions"

    # UUID: tahmin edilemez; /actions/1/approve gibi sırayla denenemez.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_runs.id"))
    tool_name: Mapped[str] = mapped_column(String(64))
    args: Mapped[dict] = mapped_column(JSONB)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[ActionStatus] = mapped_column(
        enum_col(ActionStatus), default=ActionStatus.PENDING)  # "bekleyenler" listesi (index aşağıda)
    decided_by: Mapped[str | None] = mapped_column(String(100))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Ret gerekçesi (insan yazar) ya da uygulama hatası (FAILED). Ajan bunu okuyup devam eder.
    decision_note: Mapped[str | None] = mapped_column(Text)
    # Dış işlem (Aşama 11): {server_id, server, url, tool} + dış cevap "result"; iç işlemde NULL.
    external: Mapped[dict | None] = mapped_column(JSONB)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # göndermeden önce yazılır
    receipt: Mapped[dict | None] = mapped_column(JSONB)  # karar anındaki fiş (describe)
    undo: Mapped[dict | None] = mapped_column(JSONB)  # geri almak için eski değerler; NULL = geri alınamaz
    created_at: Mapped[datetime] = created_at_col()

    __table_args__ = (Index("ix_pending_actions_run_id", "tenant_id", "run_id"),
                      Index("ix_pending_actions_status", "tenant_id", "status"))


class AgentStep(TenantScoped, Base):
    """İzleme ve eval'in ham verisi. input/output maskelenmiş olarak yazılır."""
    __tablename__ = "agent_steps"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_runs.id", ondelete="CASCADE"))
    step_no: Mapped[int]
    type: Mapped[StepType] = mapped_column(enum_col(StepType))
    tool_name: Mapped[str | None] = mapped_column(String(64))
    input: Mapped[dict | None] = mapped_column(JSONB)
    output: Mapped[dict | None] = mapped_column(JSONB)
    latency_ms: Mapped[int | None]
    # Adımı üreten model (yedekleme Gemini'den Ollama'ya düşerse run.model'den farklı olur).
    model: Mapped[str | None] = mapped_column(String(200))
    # Bu adımdaki model çağrısının kullanımı; maliyet o günkü fiyatla (app/agent/pricing.py) yazılır.
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 8))
    created_at: Mapped[datetime] = created_at_col()

    __table_args__ = (
        # Aynı run'da aynı adım numarası iki kez olamaz. Bu kısıt (run_id, ...) index'i de sağlar.
        UniqueConstraint("run_id", "step_no"),
    )


# ---------- Denetim kaydı ----------

class AuditEvent(TenantScoped, Base):
    """Kim, ne zaman, neyi değiştirdi (Aşama 1c). Salt-eklenir: uygulama rolü UPDATE/DELETE yapamaz.
    Taslak sürümleri de burada (önce/sonra gövde); app/services/audit.py yazar."""
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    at: Mapped[datetime] = created_at_col()
    actor: Mapped[str] = mapped_column(String(100))  # e-posta, "api:<ad>", "OpsAgent", "cli", "system"
    actor_user_id: Mapped[int | None] = mapped_column()  # FK yok: kullanıcı silinse de kayıt kalır
    action: Mapped[str] = mapped_column(String(64))
    target_type: Mapped[str] = mapped_column(String(32))
    target_id: Mapped[str] = mapped_column(String(64))
    before: Mapped[dict | None] = mapped_column(JSONB)
    after: Mapped[dict | None] = mapped_column(JSONB)

    __table_args__ = (Index("ix_audit_events_target", "tenant_id", "target_type", "target_id", "at"),
                      Index("ix_audit_events_at", "tenant_id", "at"))


# ---------- Webhook (Aşama 5a) ----------

class WebhookEndpoint(TenantScoped, Base):
    """Kiracının olay alacağı adres. Sır saklanmaz: secret_version'dan türetilir (services/webhooks.py::secret_for)."""
    __tablename__ = "webhook_endpoints"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(500))
    events: Mapped[list] = mapped_column(JSONB)  # abone olunan olay adları
    active: Mapped[bool] = mapped_column(default=True)
    secret_version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = created_at_col()


class WebhookDelivery(TenantScoped, Base):
    """Giden kutusu satırı: olay onayla aynı transaction'da yazılır; id aynı zamanda webhook-id (tekrar ayıklama)."""
    __tablename__ = "webhook_deliveries"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    endpoint_id: Mapped[int] = mapped_column(ForeignKey("webhook_endpoints.id", ondelete="CASCADE"))
    event: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[DeliveryStatus] = mapped_column(enum_col(DeliveryStatus), default=DeliveryStatus.PENDING)
    attempts: Mapped[int] = mapped_column(default=0)
    last_status_code: Mapped[int | None] = mapped_column()
    last_error: Mapped[str | None] = mapped_column(Text)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()

    endpoint: Mapped[WebhookEndpoint] = relationship()

    __table_args__ = (Index("ix_webhook_deliveries_tenant_created", "tenant_id", "created_at"),
                      Index("ix_webhook_deliveries_endpoint_created", "endpoint_id", "created_at"))


# ---------- Mail iletme (DECISIONS #78) ----------

class MailRule(TenantScoped, Base):
    """Hangi konudaki mail kime iletilir. Ajan adı ve açıklamayı görür, adresleri görmez (services/mail_rules.py)."""
    __tablename__ = "mail_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(Text)
    recipients: Mapped[list] = mapped_column(JSONB)
    cc: Mapped[list] = mapped_column(JSONB, default=list)
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = created_at_col()

    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_mail_rules_tenant_name"),)


class WorkClaim(TenantScoped, Base):
    """İş kuyruğundaki işi kim üstlendi (services/work_queue.py). İş bitince satır kalır, listeye etkisi yok.
    shortcut: eski satırlar silinmiyor (iş başına bir satır); büyürse saatlik temizliğe eklenir."""
    __tablename__ = "work_claims"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))  # action | draft | run
    ref: Mapped[str] = mapped_column(String(40))  # işin kendi tablosundaki kimliği
    user_id: Mapped[int] = mapped_column()
    display: Mapped[str] = mapped_column(String(200))  # o anki e-posta: kişi ekipten ayrılsa da okunur
    claimed_at: Mapped[datetime] = created_at_col()
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # sadece run: "yapılacak bir şey yok"

    __table_args__ = (UniqueConstraint("tenant_id", "kind", "ref", name="uq_work_claims_item"),)


# ---------- Widget (Aşama 5b) ----------

class WidgetConfig(Base):
    """Kiracının gömülebilir formu. Platform tablosu (RLS yok): herkese açık istek kiracıyı public_key ile bulur.
    public_key gizli değil (kiracının sitesinde görünür); döndürülünce eski anahtar çalışmaz."""
    __tablename__ = "widget_configs"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), unique=True)
    public_key: Mapped[str] = mapped_column(String(40), unique=True)
    enabled: Mapped[bool] = mapped_column(default=False)
    allowed_origins: Mapped[list] = mapped_column(JSONB, default=list)
    placement: Mapped[str] = mapped_column(String(10), default="launcher")
    color: Mapped[str] = mapped_column(String(7), default="#2f5d50")
    language: Mapped[str] = mapped_column(String(2), default="tr")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())


class WidgetSubmission(TenantScoped, Base):
    """Formdan gelen her gönderim. Ham IP ve ham anahtar saklanmaz (özetleri)."""
    __tablename__ = "widget_submissions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(200))
    contact_name: Mapped[str] = mapped_column(String(100))
    company_name: Mapped[str] = mapped_column(String(200))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)  # GÜVENİLMEYEN VERİ
    category: Mapped[TicketCategory] = mapped_column(enum_col(TicketCategory))
    token_hash: Mapped[str | None] = mapped_column(String(64))  # doğrulama anahtarının SHA-256'sı
    status: Mapped[SubmissionStatus] = mapped_column(enum_col(SubmissionStatus))
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey("tickets.id", ondelete="SET NULL"))
    ip_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = created_at_col()
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_widget_submissions_token", "tenant_id", "token_hash"),)


# ---------- İş kuyruğu ----------

class Job(Base):
    """Arka plan işi (ajan çalıştırma, indeksleme). Worker SKIP LOCKED ile alır.

    Kuyruk Postgres'te: iş, onu doğuran kayıtla (run, makale) aynı transaction'da eklenir;
    ikisinden biri yazılıp öteki kaybolamaz (Redis'te bunun için outbox gerekirdi).
    """
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Platform kuyruğu: RLS yok (worker tüm kiracıların işini alır), ama iş kiracısını taşır; worker
    # işleyiciyi bu kiracının bağlamında çalıştırır. Varsayılan: enqueue eden oturumun kiracısı.
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), server_default=TENANT_DEFAULT)
    kind: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[JobStatus] = mapped_column(enum_col(JobStatus), default=JobStatus.QUEUED)
    attempts: Mapped[int] = mapped_column(default=0)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Son denemenin başlangıcı (locked_at iş bitince temizlenir). Kuyrukta bekleme = started_at - created_at.
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_col()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # Worker'ın sorgusu: "şu türlerde, vakti gelmiş, sıradaki iş".
        Index("ix_jobs_status_run_after", "status", "run_after"),
    )


# ---------- Kimlik (Aşama 1b, DECISIONS #41) ----------
# Hepsi platform tablosu: kiracı bilinmeden okunur (girişte kullanıcının şirketleri, API anahtarının
# şirketi), bu yüzden RLS yok. Uygulama rolü en az yetkiyle erişir (migration b2c3d4e5f6a7);
# kullanıcı, üyelik ve anahtar sadece sahip rolüyle (seed, python -m app.admin) oluşur.


class User(Base):
    """Bir kişi. Tek hesap, çok şirket: şirket ve rol Membership'te."""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254))  # küçük harfe çevrilmiş (services/auth.normalize_email)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = created_at_col()
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Büyük/küçük harf farkı ayrı hesap açtırmasın: unique lower(email) üzerinde.
    __table_args__ = (Index("uq_users_email_lower", func.lower(email), unique=True),)


class Membership(Base):
    __tablename__ = "memberships"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    role: Mapped[Role] = mapped_column(enum_col(Role))
    created_at: Mapped[datetime] = created_at_col()
    # Zil: bu andan yeni bildirimler okunmamış (services/notifications.py). Uygulama rolü sadece bu kolonu yazar.
    notifications_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (UniqueConstraint("user_id", "tenant_id", name="uq_memberships_user_tenant"),)


class LoginCode(Base):
    """E-posta giriş kodu. Kodun kendisi değil, SECRET_KEY ile HMAC özeti saklanır."""
    __tablename__ = "login_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    code_hash: Mapped[str] = mapped_column(String(64))
    purpose: Mapped[str] = mapped_column(String(10), default="LOGIN", server_default="LOGIN")  # LOGIN | INVITE
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()

    __table_args__ = (Index("ix_login_codes_email_created", "email", "created_at"),)


class SignupCode(Base):
    """Kayıt kodu (Aşama 6a): LoginCode deseni + bekleyen şirket bilgisi. Kod doğrulanmadan şirket açılmaz."""
    __tablename__ = "signup_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    code_hash: Mapped[str] = mapped_column(String(64))
    company_name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()


class Invite(TenantScoped, Base):
    """Ekip daveti (Aşama 6a). Token'ın kendisi değil sha256 özeti; kabul accept_invite fonksiyonunda."""
    __tablename__ = "invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    role: Mapped[Role] = mapped_column(enum_col(Role))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by: Mapped[str] = mapped_column(String(254))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()


class AuthSession(Base):
    """Panel oturumu. Çerezde rastgele token, burada sadece sha256 özeti (DB sızsa da çerez üretilemez)."""
    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))  # seçilen şirket
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = created_at_col()
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # mutlak süre sınırı
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(200))


class ApiKey(Base):
    """Kiracı başına API anahtarı: oa_<prefix>_<secret>. Önek görünür (hangi anahtar), secret'ın özeti saklanır."""
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(100))
    prefix: Mapped[str] = mapped_column(String(16), unique=True)
    key_hash: Mapped[str] = mapped_column(String(64))
    role: Mapped[Role] = mapped_column(enum_col(Role))
    created_at: Mapped[datetime] = created_at_col()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RateLimit(Base):
    """Sabit pencereli sayaç (app/core/ratelimit.py::PostgresRateLimiter)."""
    __tablename__ = "rate_limits"

    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    count: Mapped[int]


# Kiracıya ait tablolar: RLS politikası (migration a1b2c3d4e5f6) ve sızıntı testleri bu listeyi kullanır.
TENANT_TABLES = [m.__tablename__ for m in (Plan, Customer, Subscription, Ticket, TicketMessage, Article,
                                           DocChunk, AgentRun, PendingAction, AgentStep, AuditEvent,
                                           WidgetSubmission)]


# ---------- Bilgi kaynağı: tarayıcı (Aşama 5c) ----------

class CrawlSource(TenantScoped, Base):
    """Kiracının yardım merkezi adresi + tarama sınırları + son taramanın özeti. Kiracı başına tek satır."""
    __tablename__ = "crawl_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    start_url: Mapped[str] = mapped_column(String(500))
    active: Mapped[bool] = mapped_column(default=True)
    max_pages: Mapped[int] = mapped_column(default=200)
    max_depth: Mapped[int] = mapped_column(default=3)
    interval_days: Mapped[int] = mapped_column(default=7)
    last_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(20))  # RUNNING / OK / LIMIT / FAILED
    last_error: Mapped[str | None] = mapped_column(Text)
    pages_seen: Mapped[int] = mapped_column(default=0)
    pages_changed: Mapped[int] = mapped_column(default=0)
    pages_removed: Mapped[int] = mapped_column(default=0)

    __table_args__ = (UniqueConstraint("tenant_id", name="uq_crawl_sources_tenant"),
                      CheckConstraint("max_pages BETWEEN 1 AND 1000", name="ck_crawl_max_pages"),
                      CheckConstraint("max_depth BETWEEN 0 AND 5", name="ck_crawl_max_depth"),
                      CheckConstraint("interval_days BETWEEN 1 AND 30", name="ck_crawl_interval"))


# ---------- Dış MCP sunucuları (DECISIONS #55) ----------

class McpServer(TenantScoped, Base):
    """Kiracının bağladığı dış MCP sunucusu. Token saklanmaz: token_version'dan türetilir
    (services/mcp_servers.py::token_for). tools: son araç listesi; enabled_tools: ajana açılanlar."""
    __tablename__ = "mcp_servers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(20))  # ajandaki araç öneki: <name>__<araç>; değişmez
    label: Mapped[str] = mapped_column(String(40))  # panelde görünen ad (serbest); name bundan türetilir
    url: Mapped[str] = mapped_column(String(500))
    auth: Mapped[McpAuth] = mapped_column(enum_col(McpAuth))
    token_version: Mapped[int] = mapped_column(default=1)
    tools: Mapped[list] = mapped_column(JSONB, default=list)
    enabled_tools: Mapped[list] = mapped_column(JSONB, default=list)
    active: Mapped[bool] = mapped_column(default=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = created_at_col()

    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_mcp_servers_tenant_name"),)


class DemoOutbox(TenantScoped, Base):
    """Demo kiracısının e-postaları ve webhook çağrıları: dışarı gitmez, panelde Giden kutusunda görünür
    (app/services/outbox.py). Demo silinince CASCADE ile gider."""
    __tablename__ = "demo_outbox"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    kind: Mapped[OutboxKind] = mapped_column(enum_col(OutboxKind))
    recipient: Mapped[str] = mapped_column(String(500))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_col()
