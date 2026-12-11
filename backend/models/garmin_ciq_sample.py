"""garmin_ciq_samples — dávkový, idempotentní příjem vzorků z Connect IQ (v2).

═══════════════════════════════════════════════════════════════════════════
PROČ NOVÁ TABULKA A NE ``garmin_realtime_readings`` — ROZHODNUTÍ A DŮVODY
═══════════════════════════════════════════════════════════════════════════
Zadání se ptalo, jestli nové metriky nacpat do stávající
``garmin_realtime_readings``. Odpověď je **ne, ale ta stará tabulka zůstává
a dál se do ní zapisuje** (viz „ZRCADLENÍ" níž). Důvody, proč sama o sobě
nestačí:

1. **Nemá ``device_id``.** Kontrakt v2 staví idempotenci na klíči
   ``(user_id, device_id, metric, timestamp)``. Stará tabulka má UNIQUE
   ``(user_id, timestamp)``, takže dvoje hodinky téhož uživatele by si vzorky
   navzájem přepisovaly — a přesně o „víc typů hodinek" v tomhle kroku jde.
2. **Je široká (sloupec = metrika).** Kontrakt jich vypisuje deset a další
   přibudou; každá by znamenala migraci a další většinou prázdný sloupec.
3. **Nejde z ní spočítat ``cursor`` bez podmínek na NULL.** Kurzor per metrika
   („poslední timestamp, který server u téhle metriky SKUTEČNĚ má") je celý
   smysl v2 protokolu. Nad úzkou tabulkou je to ``MAX(timestamp)`` po prefixu
   unikátního indexu; nad širokou by to bylo ``MAX(timestamp) WHERE hr IS NOT
   NULL`` zvlášť pro každý sloupec.
4. **Nejde spolehlivě spočítat duplicity.** ``ON CONFLICT DO NOTHING
   ... RETURNING`` nad úzkou tabulkou vrátí přesně vložené řádky → ``accepted``
   a ``duplicates`` jsou exaktní. Nad širokou tabulkou s ``DO UPDATE``
   + ``COALESCE`` se „duplicita" nedá odlišit od „doplnění chybějícího
   sloupce" bez dalšího čtení.

Cena rozhodnutí: jeden řádek na vzorek místo jednoho na časové razítko.
Při ~1 vzorku/min a čtyřech metrikách to je ~2,1 mil. řádků/rok/uživatele.
Proto je tu retence (viz ``cleanup_tasks.GARMIN_CIQ_SAMPLES_RETENTION_DAYS``,
365 dní shodně s ``garmin_realtime_readings``) a proto je řádek úmyslně úzký.

ZRCADLENÍ DO ``garmin_realtime_readings`` (⚠️ nemazat)
------------------------------------------------------
Čtyři historické metriky (``heart_rate``, ``body_battery``, ``stress``,
``steps``) zapisuje ``POST /garmin-ciq/batch`` **navíc** i do staré tabulky,
protože na ní visí:
  * denní rollup ``GarminService.aggregate_realtime_to_daily`` →
    ``garmin_daily_data`` (a přes něj doktorský report),
  * ``GET /garmin-ciq/latest`` a ``/history`` (grafy BB/stres na dashboardu),
  * datová vrstva pro modely.
Bez zrcadlení by přechod widgetu na ``/batch`` tiše odřízl dashboard i report.
Zápis jde stejným UPSERTem jako starý ``/data`` (AUD8-028), takže se nic
nezduplikuje.

⭐ ``resting_heart_rate`` TU JE — A JE TO JEDINÝ SPRÁVNÝ ZDROJ (2026-08-27)
---------------------------------------------------------------------------
Hodinky ho posílají jako ``UserProfile.getProfile().averageRestingHeartRate``,
tedy klidový tep spočítaný GARMINEM (**sedmidenní klouzavý průměr**, ne hodnota
dne). Ukládá se sem jako obyčejný vzorek a ``aggregate_realtime_to_daily`` si ho
odtud bere do ``garmin_daily_data.resting_heart_rate``.

⛔ **Nikdy se nesmí dopočítávat jako ``MIN(HR)``** — denní minimum tepu není
klidový tep (nález B2) a s hustšími daty widgetu v2 klesalo systematicky dolů,
takže v doktorském reportu vznikal neexistující sestupný trend. Tenhle dopočet
byl 27. 8. 2026 z rollupu odstraněn; kdo ho tam vrátí, vrátí i tu chybu.

⛔ ZÁMĚRNĚ SE NEZRCADLÍ do ``garmin_realtime_readings`` — ta tabulka pro něj
sloupec nemá a hlavně to není okamžikové měření, které by do tabulky minutových
vzorků patřilo.
"""
from datetime import datetime

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class GarminCiqSample(Base):
    __tablename__ = "garmin_ciq_samples"
    __table_args__ = (
        # ⭐ Idempotence přesně podle kontraktu v2. Zároveň JEDINÝ index, který
        # obsluhuje výpočet kurzoru: ``MAX(timestamp)`` s rovností na prvních
        # třech sloupcích jde po prefixu tohohle indexu.
        Index(
            "ux_garmin_ciq_samples_key",
            "user_id", "device_id", "metric", "timestamp",
            unique=True,
        ),
        # Retence — DELETE ... WHERE timestamp < cutoff napříč uživateli.
        Index("ix_garmin_ciq_samples_timestamp", "timestamp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    #: Náhodné ID instalace z ``Application.Storage`` hodinek (NE sériové číslo).
    #: NOT NULL — v unikátním indexu by NULL znamenal „nikdy se nerovná",
    #: tedy žádnou idempotenci. Neznámé zařízení dostane zástupnou hodnotu.
    device_id: Mapped[str] = mapped_column(String(64), nullable=False)
    #: Jedna z ``routers/garmin_ciq.BATCH_METRICS``. Volný String (ne enum),
    #: aby nová metrika nepotřebovala migraci — povolený seznam vynucuje API.
    metric: Mapped[str] = mapped_column(String(24), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    #: Float i pro celočíselné metriky: SpO₂ a respirace jsou desetinné a jeden
    #: sloupec je lacinější než dva. Zaokrouhlení řeší čtenář.
    value: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
