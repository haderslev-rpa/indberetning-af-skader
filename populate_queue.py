"""
Producer til skadeindberetninger fra Microsoft Forms.

Flow:
1. Start Playwright.
2. Log ind på Microsoft Forms med oplysninger fra .env.
3. Synkroniser Forms med Excel Online.
4. Hent alle besvarelser.
5. Luk browseren.
6. Kontrollér eksisterende work items.
7. Opret kun nye work items.

Ingen lokale Excel-filer oprettes.
Eksisterende work items slettes ikke.
"""

from __future__ import annotations

import logging
import os

from datetime import date, datetime
from typing import Any

from dotenv import load_dotenv

from playwright.async_api import (
    Page,
    TimeoutError as PlaywrightTimeoutError,
)

from automation_server_client import (
    Workqueue,
    WorkItemStatus,
)

from q_haderslev_vbo.automation_server.ats_update_item_data import (
    update_item_data,
)

from q_haderslev_vbo.playwright.browser_session import (
    BrowserSession,
)

from q_ms_forms.functionality.excel_sync import (
    sync_excel_responses,
)

from configuration import (
    FORMS_URL,
    FORMS_LOGIN_CREDENTIAL_NAME,
    EXCEL_SHARE_URL,
    EXCEL_CREDENTIAL_NAME,
    EXCEL_SHEET_NAME,
    EXCEL_ID_COLUMN,
    FORMS_SYNC_TIMEOUT_MS,
    FORMS_SYNC_POLL_SECONDS,
    REFERENCE_PREFIX,
    MS_LOGIN_EMAIL,
    MS_LOGIN_PASSWORD,
)


# ------------------------------------------------------------
# MILJØVARIABLER
# ------------------------------------------------------------
load_dotenv()


# ------------------------------------------------------------
# LOGGING
# ------------------------------------------------------------
logger = logging.getLogger(__name__)


# ------------------------------------------------------------
# EXCEL-KOLONNER
# ------------------------------------------------------------
KOLONNER = {
    "Id": "forms_id",
    "Starttidspunkt": "starttidspunkt",
    "Færdiggørelsestidspunkt": "faerdiggoerelsestidspunkt",
    "Mail": "mail",
    "Navn": "navn",
    "Registreringsnummer på køretøj": "registreringsnummer",
    "Skadessted": "skadessted",
    "By": "by",
    "Skadesdato": "skadesdato",
    "Hvornår er skaden sket?": "skadestidspunkt",
    "Beskrivelse af skaden": "beskrivelse_af_skaden",
    "Hvad er der sket skade på?": "beskadiget_genstand",
    "Upload billeder af skaden": "billeder_af_skaden",
    "Er der en modpart i skaden?": "er_der_modpart",
    "Var der nogle vidner til skaden/uheldet?": "er_der_vidner",
    "Navn på modpart": "modpart_navn",
    "Modparts telefonnummer": "modpart_telefonnummer",
    "Modparts email": "modpart_email",
    "Er der sket skade på Modparts køretøj?": "skade_paa_modparts_koeretoej",
    "Registreringsnummer på modparts køretøj": "modparts_registreringsnummer",
    "Navn1": "vidne_navn",
    "Telefonnummer": "vidne_telefonnummer",
    "Email": "vidne_email",
    "Vælg hvad der er sket fra Dropdown menuen": "haendelsestype",
    "Beskriv hvad der er sket": "haendelsesbeskrivelse",
    "ID": "forms_id",
    "Navn2": "navn2",
    "Registreringsnummer på modparts køretøj2": "modparts_registreringsnummer2",
}


# ------------------------------------------------------------
# MICROSOFT LOGIN
# ------------------------------------------------------------

async def login_microsoft(
    page: Page,
    forms_url: str,
) -> None:
    """
    Midlertidigt Microsoft-login via .env.

    Logger ind, hvis Microsoft kræver det.
    Venter på Forms-domænet efter login.
    """

    logger.info("Åbner Microsoft Forms")

    await page.goto(
        forms_url,
        wait_until="domcontentloaded",
    )

    email_input = page.locator("#i0116")
    password_input = page.locator("#i0118")

    try:
        # ----------------------------------------------------
        # VENT PÅ LOGIN ELLER FORMS
        # ----------------------------------------------------
        await page.wait_for_function(
            """
            () => {
                const host = window.location.hostname;

                const loginVisible =
                    document.querySelector('#i0116') !== null ||
                    document.querySelector('#i0118') !== null;

                const formsLoaded =
                    host === 'forms.cloud.microsoft' &&
                    document.readyState === 'complete';

                return loginVisible || formsLoaded;
            }
            """,
            timeout=30000,
        )

        # ----------------------------------------------------
        # ALLEREDE LOGGET IND
        # ----------------------------------------------------
        if (
            "forms.cloud.microsoft" in page.url
            and not await email_input.is_visible()
            and not await password_input.is_visible()
        ):
            logger.info("Microsoft Forms er allerede åbnet")
            return

        # ----------------------------------------------------
        # LOGIN VIA .ENV
        # ----------------------------------------------------
        if not MS_LOGIN_EMAIL or not MS_LOGIN_PASSWORD:
            raise RuntimeError(
                "MS_LOGIN_EMAIL eller MS_LOGIN_PASSWORD mangler i .env"
            )

        logger.info("Microsoft-login kræves")

        if await email_input.is_visible():
            await email_input.fill(MS_LOGIN_EMAIL)
            await page.locator("#idSIButton9").click()

        await password_input.wait_for(
            state="visible",
            timeout=30000,
        )

        await password_input.fill(MS_LOGIN_PASSWORD)
        await page.locator("#idSIButton9").click()

        # ----------------------------------------------------
        # STAY SIGNED IN
        # ----------------------------------------------------
        stay_signed_in = page.locator("#idSIButton9")

        try:
            await stay_signed_in.wait_for(
                state="visible",
                timeout=5000,
            )

            await stay_signed_in.click()

        except PlaywrightTimeoutError:
            pass

        # ----------------------------------------------------
        # VENT PÅ FORMS
        # ----------------------------------------------------
        logger.info("Venter på Microsoft Forms")

        await page.wait_for_url(
            "https://forms.cloud.microsoft/**",
            wait_until="domcontentloaded",
            timeout=60000,
        )

        logger.info("Microsoft-login gennemført")

    except PlaywrightTimeoutError as error:
        raise RuntimeError(
            "Microsoft-login blev ikke gennemført. "
            f"Aktuel URL: {page.url.split('?')[0]}"
        ) from error
    
# ------------------------------------------------------------
# JSON-KONVERTERING
# ------------------------------------------------------------
def _json_vaerdi(value: Any) -> Any:
    """
    Konverterer Excel-værdier til JSON-kompatible værdier.
    """

    if isinstance(value, (date, datetime)):
        return value.isoformat()

    if value is None or isinstance(
        value,
        (str, int, float, bool),
    ):
        return value

    return str(value)


# ------------------------------------------------------------
# DUBLETKONTROL
# ------------------------------------------------------------
def _findes_i_koe(
    workqueue: Workqueue,
    reference: str,
) -> bool:
    """
    Kontrollerer om referencen allerede findes i køen.

    Alle work-item-statusser kontrolleres.
    """

    for status in WorkItemStatus:

        matches = workqueue.get_item_by_reference(
            reference=reference,
            status=status,
        )

        if matches:
            return True

    return False


# ------------------------------------------------------------
# QUEUE-MODE (PRODUCER)
# ------------------------------------------------------------
async def populate_queue(
    workqueue: Workqueue,
    debug: bool = False,
) -> None:
    """
    Henter synkroniserede Forms-besvarelser.

    Opretter kun work items for nye Forms-ID'er.
    """

    logger.info(
        "Starter populate_queue (debug=%s)",
        debug,
    )

    # --------------------------------------------------------
    # PLAYWRIGHT
    # --------------------------------------------------------
    headless = (
        os.getenv("HEADLESS", "true").lower() == "true"
    )

    session = BrowserSession(
        headless=headless,
        debug=debug,
    )

    # --------------------------------------------------------
    # MICROSOFT FORMS
    # --------------------------------------------------------
    try:
        await session.start()

        page = await session.new_page()

        # ----------------------------------------------------
        # 1. LOGIN VIA .ENV
        # ----------------------------------------------------
        logger.info(
            "Starter Microsoft-login"
        )

        await login_microsoft(
            page=page,
            forms_url=FORMS_URL,
        )

        # ----------------------------------------------------
        # 2. SYNKRONISER EXCEL
        # ----------------------------------------------------
        logger.info(
            "Starter synkronisering af Forms og Excel"
        )

        responses = await sync_excel_responses(
            page=page,
            forms_url=FORMS_URL,
            excel_share_url=EXCEL_SHARE_URL,
            credential_name=FORMS_LOGIN_CREDENTIAL_NAME,
            excel_credential_name=EXCEL_CREDENTIAL_NAME,
            sheet_name=EXCEL_SHEET_NAME,
            id_column=EXCEL_ID_COLUMN,
            timeout_ms=FORMS_SYNC_TIMEOUT_MS,
            poll_interval_seconds=FORMS_SYNC_POLL_SECONDS,
        )

        logger.info(
            "Synkronisering afsluttet: %s besvarelser",
            len(responses),
        )

    finally:
        # ----------------------------------------------------
        # LUK BROWSER
        # ----------------------------------------------------
        await session.close()

        logger.info(
            "Forms-browser lukket"
        )

    # --------------------------------------------------------
    # INGEN BESVARELSER
    # --------------------------------------------------------
    if not responses:

        logger.info(
            "Ingen Forms-besvarelser fundet"
        )

        return

    # --------------------------------------------------------
    # VALIDÉR BESVARELSER
    # --------------------------------------------------------
    sete_ider: set[int] = set()

    for response in responses:

        response_id = response.response_id

        if response_id in sete_ider:

            raise RuntimeError(
                f"Dubleret Forms-ID: {response_id}"
            )

        sete_ider.add(response_id)

        ukendte = set(response.data) - set(KOLONNER)

        if ukendte:

            raise RuntimeError(
                f"Ukendte kolonner for Forms-ID {response_id}: "
                f"{sorted(ukendte)}. "
                "Opdatér KOLONNER før kørsel."
            )

    # --------------------------------------------------------
    # OPRET WORK ITEMS
    # --------------------------------------------------------
    oprettet = 0
    sprunget_over = 0

    for response in responses:

        response_id = response.response_id

        reference = (
            f"{REFERENCE_PREFIX}-{response_id}"
        )

        # ----------------------------------------------------
        # KONTROLLÉR EKSISTERENDE ITEM
        # ----------------------------------------------------
        if _findes_i_koe(
            workqueue,
            reference,
        ):

            logger.info(
                "Springer over eksisterende item: %s",
                reference,
            )

            sprunget_over += 1

            continue

        # ----------------------------------------------------
        # OPBYG BOX
        # ----------------------------------------------------
        box = {
            python_navn: _json_vaerdi(
                response.data.get(excel_navn)
            )
            for excel_navn, python_navn in KOLONNER.items()
        }

        box["forms_id"] = response_id

        # ----------------------------------------------------
        # OPRET DATA
        # ----------------------------------------------------
        data_json: dict[str, Any] = {}

        update_item_data(
            data_json,
            box_updates=box,
            update=False,
        )

        # ----------------------------------------------------
        # OPRET WORK ITEM
        # ----------------------------------------------------
        workqueue.add_item(
            data=data_json,
            reference=reference,
        )

        logger.info(
            "Oprettede item %s",
            reference,
        )

        oprettet += 1

    # --------------------------------------------------------
    # RESULTAT
    # --------------------------------------------------------
    logger.info(
        "Færdig: %s læst, %s oprettet, %s sprunget over.",
        len(responses),
        oprettet,
        sprunget_over,
    )