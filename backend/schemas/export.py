from datetime import timedelta
from enum import Enum
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, Field, model_validator


# ═══════════════════════════════════════════════════════════════════════════
#  ⭐ Export pro lékaře: „zahrnout / vynechat" zdroje, které pacient nepoužívá
#  (2026-09-09). ⛔ KONTRAKT OPSANÝ Z HOTOVÉHO MOBILU (APK 1.2.0+4,
#  ``mobile/lib/presentation/widgets/export_unused_sources_dialog.dart``) —
#  názvy polí se ⛔ nemění, mobil je parsuje do písmene.
# ═══════════════════════════════════════════════════════════════════════════

class UnusedSourceWithData(BaseModel):
    """Jedna položka ``sources[]`` z ``GET /export/unused-sources-with-data``.

    Mobil je tolerantní (chybějící ``label`` ⇒ použije ``key``, chybějící
    ``days_with_data`` ⇒ 0, položka bez ``key`` se zahodí) — my ale posíláme
    vždy všechno, ať dialog nikdy neukazuje technický klíč místo jména.
    """
    #: Klíč zdroje z ``wearable_source_registry`` — PŘESNĚ tenhle řetězec
    #: mobil pošle zpátky v ``exclude_sources``.
    key: str
    #: Lidský název pro dialog (už lokalizovaný, např. „Hodinky Garmin").
    label: str
    #: ``dont_use`` / ``pause`` — v dialogu se nezobrazuje, jen diagnostika.
    intent: str
    #: Kolik dnů v exportovaném období má tenhle zdroj data (> 0, jinak by
    #: položka v seznamu vůbec nebyla).
    days_with_data: int


class UnusedSourcesWithDataResponse(BaseModel):
    """⭐ Prázdný seznam = „není se na co ptát" ⇒ mobil ⛔ neukáže dialog.
    Je to zároveň bezpečná odpověď při jakémkoli selhání (viz router)."""
    sources: list[UnusedSourceWithData] = Field(default_factory=list)


class ExportGenerateBody(BaseModel):
    """Volitelné tělo ``POST /export/generate``.

    🔴 Chybějící tělo NEBO prázdný seznam = PŘESNĚ dnešní chování (starší APK
    tělo neposílá vůbec; nové APK při „Zahrnout" taky ne). Jen neprázdný
    seznam něco mění — a to ⛔ jen pro ten jeden export (server volbu
    NEUKLÁDÁ jako preferenci, viz ``generate_report``).

    Klíče se validují v routeru proti registru (neznámý ⇒ 422, ⛔ ne tiché
    ignorování — pacient by věřil, že zdroj vynechal, a lékařka by ho viděla).

    ⚠️ ``extra="ignore"`` ZÁMĚRNĚ (ne ``forbid`` jako u ``/data-sources``):
    tohle tělo je na cestě k vytvoření zprávy pro lékaře. Kdyby budoucí APK
    přidalo pole dřív, než ho server zná, ⛔ nesmí kvůli tomu spadnout
    generování reportu pro všechny. Neznámé POLE ignorujeme; neznámý
    KLÍČ ZDROJE ne — to je rozdíl mezi „nerozumím formátu" a „nerozumím
    tomu, co pacient chce vynechat".
    """
    exclude_sources: list[str] = Field(default_factory=list)

    #: ⚖️ 18. 9. 2026 — POTVRZENÍ ÚKONU „vydávám veřejný odkaz ven".
    #:
    #: ⭐ Nahradilo souhlas ``report_sharing`` (odebrán z ``ConsentPurpose``):
    #: majitel rozhodl, že se potvrzuje POKAŽDÉ znovu, ⛔ ne jednou trvalým
    #: přepínačem. Znění věty, kterou člověk vidí, žije v ``.arb`` appky —
    #: je to běžná UI kopie, ⛔ ne právní text souhlasu.
    #:
    #: ⭐ TŘI STAVY, ⛔ ne dva — a to je celé jádro:
    #:   ``True``  → člověk potvrdil ⇒ token se založí + zapíše se čas.
    #:   ``False`` → člověk ODMÍTL ⇒ **422 a token ⛔ vůbec nevznikne**.
    #:   ``None``  → ❔ **NEVÍME** ⇒ token se založí, čas zůstane NULL.
    #:
    #: 🔴 PROČ ``None`` PROJDE — a proč to ⛔ není díra:
    #: v telefonu majitele běží APK 1.9.0+15, které tohle pole ⛔ neumí
    #: poslat. Kdyby chybějící pole znamenalo odmítnutí, přestalo by
    #: **dnes nasazené appce fungovat vytvoření zprávy pro lékaře** —
    #: ⛔ a to je přesně ta ztráta funkčnosti, která má v tomhle projektu
    #: vždycky přednost před čistotou.
    #: ⚠️ ⛔ NEZELENÁ SE tím ale nic: NULL v DB znamená ❔ *nevíme*, ⛔ ne
    #: „potvrzeno". Až staré APK dožije, smí se ``None`` překlopit na 422 —
    #: ⛔ ale ⛔ ne dřív a ⛔ ne potichu (viz backlog).
    sharing_acknowledged: bool | None = None

    #: 🔎 23. 9. 2026 — KDO potvrzení tvrdí: verze klienta (``1.9.1+16``).
    #:
    #: ⭐ Tentýž řetězec, který appka posílá v heartbeatu dohledu
    #: (``MonitorHeartbeatIn.app_version``) a v telemetrii chyb —
    #: ``DeviceContext.knownAppVersion`` z ``package_info_plus``. ⛔ Žádný
    #: nový mechanismus, ⛔ žádná ručně zrcadlená konstanta. Stejný strop
    #: délky (32) jako heartbeat a sloupec ``report_tokens.sharing_ack_client``.
    #:
    #: ❔ Chybí ⇒ NULL na tokenu = **NEVÍME** (starší APK pole neposílá;
    #: appka, která verzi ještě nezjistila, pole VYNECHÁ). ⛔ Server nikdy
    #: nedosazuje výchozí hodnotu. ⭐ Zapíše se JEN spolu s potvrzením
    #: (``sharing_acknowledged=True``) — verze bez potvrzení nemá co dokládat.
    sharing_ack_client: Annotated[str | None, Field(max_length=32)] = None

    model_config = {"extra": "ignore"}


class ExportFormat(str, Enum):
    json = "json"
    csv = "csv"


class ExportRequest(BaseModel):
    format: ExportFormat = ExportFormat.json
    from_dt: AwareDatetime = Field(alias="from")
    to_dt: AwareDatetime = Field(alias="to")

    model_config = {"populate_by_name": True}

    @model_validator(mode="after")
    def validate_range(self) -> "ExportRequest":
        if self.from_dt >= self.to_dt:
            raise ValueError("'from' must be before 'to'")
        if (self.to_dt - self.from_dt) > timedelta(days=90):
            raise ValueError("Export range cannot exceed 90 days")
        return self
