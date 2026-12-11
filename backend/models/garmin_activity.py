"""garmin_activities — DOKONČENÉ AKTIVITY z Connect IQ widgetu (v2).

PROČ TAHLE TABULKA EXISTUJE
---------------------------
Cílový uživatel s DM1 sportuje. Aerobní zátěž glykémii typicky sráží
(hypo umí přijít i hodiny po skončení), anaerobní ji naopak zvedá, a zvýšená
citlivost na inzulín drží dlouho po cvičení. Z holé CGM křivky se to od sebe
oddělit **nedá** — chybí informace, KDY a JAK dlouho se cvičilo. Interval
aktivity je ta chybějící osa.

⛔ Z ničeho, co se nad touhle tabulkou počítá, nesmí vzniknout doporučení
   k dávkování. Popisujeme data, nic víc.

PROČ NE ``garmin_ciq_samples``
------------------------------
Vzorek je BOD v čase (``[ts, hodnota]``), aktivita je INTERVAL se sportem,
subsportem a vzdáleností. Jiná kardinalita (jednotky denně vs. tisíce), jiné
dotazy (překryv intervalů vs. ``MAX(timestamp)``), jiný idempotenční klíč.
Nacpat je do úzké tabulky vzorků by znamenalo buď pět „metrik" na jednu
aktivitu bez možnosti je spolehlivě spojit zpátky, nebo JSON ve sloupci
``value``.

IDEMPOTENCE
-----------
``UNIQUE (user_id, device_id, started_at)`` — přesně podle kontraktu v2.
* ``started_at`` je klíč a **nikdy se nemění**.
* ``ended_at`` / ``duration_s`` se přepsat SMÍ (novější hlášení vyhrává).
* ``sub_sport`` a ``distance_m`` se přepisují jen z ``NULL`` na hodnotu
  (``COALESCE``): ``sub_sport`` chodí **jen** z události ``onActivityCompleted``,
  ve zpětné historii ``UserActivity`` vůbec není. Kdyby ho pozdější doslání
  z historie přepsalo na ``NULL``, přišli bychom o jediný rozdíl mezi
  „posilovna" a „běh na pásu".
* ``device_id`` je v klíči, protože dvoje hodinky jednoho uživatele mohou
  nahrát tutéž aktivitu a nesmí si přepisovat řádky.

⚠️ TIMEZONE: výhradně UTC (``DateTime(timezone=True)``). ``Time.Moment.value()``
z hodinek jsou sekundy od epochy. Lokální čas se dělá až při zobrazení —
v projektu už jednou timezone bug v reportu byl a v auditu #8 visí ``tz CGM
dedup``, takže se sem lokální čas nedostane.

⚠️ ODCHYLKA OD NÁVRHU V RESEARCHI — ODVOZENÉ SLOUPCE TU NEJSOU
--------------------------------------------------------------
Research navrhoval ukládat i ``avg_hr``, ``max_hr``, ``hr_zone_dominant``
a ``samples_in_window``. Vědomě je tu **nemáme** a počítají se až při čtení
(``services/activity_glucose_service.py``). Důvody:

1. **Data dorazí POZDĚJI než aktivita.** Hodinky pošlou aktivitu v témže
   cyklu, ve kterém teprve dobíhá čtení historie tepu, a CGM se u Libre/Dexcomu
   doplňuje serverovým pollerem s odstupem minut až hodin. Snímek pořízený
   při ingestu by byl systematicky nejhorší u té NEJČERSTVĚJŠÍ aktivity —
   tedy u té, která člověka zajímá nejvíc. A protože hodinky aktivitu po
   potvrzení už znovu nepošlou, nikdy by se neopravil.
2. **Dvě pravdy nad stejnými daty.** Počet CGM bodů uvnitř intervalu musí
   sedět s tím, co ukazuje report — a report filtruje přes
   ``export_report.CGM_SENSOR_ONLY`` (segmenty zdrojů + ``quality_flag``).
   Druhá, jednodušší definice při ingestu by dala jiné číslo než sekce, která
   je vedle. To je přesně chyba, kterou v tomhle projektu už jednou řešil
   CGM GUARD.
3. ``hr_zone_dominant`` navíc nemá čím se naplnit: zóny tepu hodinky
   neposílají a research sám říká, že zóna z řídkých vzorků je hrubý odhad.
   Prázdný sloupec je horší než žádný.

Čtení je levné — aktivit jsou jednotky denně, ne tisíce.

RETENCE
-------
Řádek má ~60 bajtů a přibývá jich pár denně, takže retenci zatím **nemá**
(na rozdíl od ``garmin_ciq_samples``, kde je 365 dní). Až přibude, patří do
``cleanup_tasks``. Pro korelaci sport↔glykémie je dlouhá historie hodnota.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class GarminActivity(Base):
    __tablename__ = "garmin_activities"
    __table_args__ = (
        # ⭐ Idempotenční klíč z kontraktu v2. Zároveň prefix pro „co už mám".
        Index(
            "ux_garmin_activities_key",
            "user_id", "device_id", "started_at",
            unique=True,
        ),
        # Report/model se ptají „aktivity uživatele v období" — bez tohohle
        # indexu by to byl sken celé tabulky.
        Index("ix_garmin_activities_user_started", "user_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    #: Náhodné ID instalace z hodinek (NE sériové číslo). NOT NULL — v unikátním
    #: indexu by NULL znamenal „nikdy se nerovná", tedy žádnou idempotenci.
    device_id: Mapped[str] = mapped_column(String(64), nullable=False)

    #: ⚠️ VŽDY UTC. Klíč idempotence — nikdy se nemění.
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    #: ``started_at + duration_s``. Přepsat se smí (novější hlášení vyhrává).
    ended_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    duration_s: Mapped[int] = mapped_column(Integer, nullable=False)

    #: ``Toybox.Activity.Sport`` — číselný enum (78 hodnot, 1=běh, 2=kolo,
    #: 10=trénink, 11=chůze…). Ukládá se ČÍSLO, ne text: je to menší,
    #: jednoznačné a nezávislé na jazyku hodinek.
    sport: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    #: ``Toybox.Activity.SubSport``. ⚠️ ČASTO ``NULL`` — chodí jen z události
    #: ``onActivityCompleted``, ve zpětné historii vůbec není.
    sub_sport: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    #: Metry. ``NULL`` u posilovny, jógy apod. — normální stav, ne chyba.
    distance_m: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    #: Odkud data přišla. Zatím jediná hodnota ``ciq_widget``; sloupec je tu
    #: kvůli budoucímu importu z Garmin Connectu / Health Connectu, aby se
    #: nesměšovaly zdroje v jedné časové řadě.
    source: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default="ciq_widget"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
