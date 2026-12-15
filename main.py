import asyncio
import logging
import sys
import os
from pprint import pprint

# ------------------------------------------------------------
# PROCESS-KODE (ÉT ITEM)
# ------------------------------------------------------------
from behandel import behandel_page

# ------------------------------------------------------------
# QUEUE-MODE (PRODUCER)
# ------------------------------------------------------------
from populate_queue import populate_queue

# ------------------------------------------------------------
# AUTOMATION SERVER
# ------------------------------------------------------------
from automation_server_client import (
    AutomationServer,
    Workqueue,
    WorkItemError,
)

from q_haderslev_vbo.automation_server.ats_update_item_data import (
    update_item_data,
)

# ------------------------------------------------------------
# PLAYWRIGHT
# ------------------------------------------------------------
from q_haderslev_vbo.playwright.browser_session import BrowserSession


# ------------------------------------------------------------
# LOGGING
# ------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    force=True,
)

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("automation_server_client").setLevel(logging.WARNING)
logging.getLogger("debugpy").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)


# ------------------------------------------------------------
# PROCESS-MODE (WORKER)
# ------------------------------------------------------------
async def process_workqueue(workqueue: Workqueue, debug: bool):
    logger.info(
        "Process workqueue mode started (debug=%s)",
        debug,
    )

    # --------------------------------------------------------
    # PLAYWRIGHT - ÉN BROWSERSESSION
    # --------------------------------------------------------
    headless = os.getenv("HEADLESS", "true").lower() == "true"

    session = BrowserSession(
        headless=headless,
        debug=debug,
    )

    await session.start()
    page = await session.new_page()

    try:
        # ----------------------------------------------------
        # NEXT ITEM
        # ----------------------------------------------------
        for item in workqueue:

            with item:
                data = item.data

                try:
                    print(
                        "==================================== "
                        "NEXT ITEM "
                        "===================================="
                    )

                    pprint(data)

                    # ----------------------------------------
                    # PROCESS-KODE
                    # ----------------------------------------
                    await behandel_page(
                        item=item,
                        session=session,
                        page=page,
                    )

                    # ----------------------------------------
                    # OPDATER ITEM DATA
                    # ----------------------------------------
                    update_item_data(
                        data,
                        item=item,
                        status="Completed",
                        status_code="Færdig",
                        state="Completed",
                    )

                    item.update(data)
                    item.complete("Completed")

                    logger.info(
                        "Item %s er færdigbehandlet",
                        item.reference,
                    )

                except WorkItemError as e:
                    # ----------------------------------------
                    # SOFT ERROR
                    # ----------------------------------------
                    logger.error(
                        "WorkItemError for item %s: %s",
                        item.reference,
                        e,
                    )

                    item.fail(str(e))

                    # Luk den eksisterende browser
                    await session.close()

                    # Start en ny browsersession
                    session = BrowserSession(
                        headless=headless,
                        debug=debug,
                    )

                    await session.start()
                    page = await session.new_page()

                except Exception as e:
                    # ----------------------------------------
                    # HARD ERROR
                    # ----------------------------------------
                    logger.exception(
                        "Uventet fejl ved item %s",
                        item.reference,
                    )

                    # Forsøg at tage screenshot
                    try:
                        if session.context and session.context.pages:
                            screenshot_page = session.context.pages[-1]

                            await session.screenshot(
                                screenshot_page,
                                f"hard_exception_{type(e).__name__}",
                                always=True,
                            )

                    except Exception:
                        logger.warning(
                            "Kunne ikke tage screenshot ved hard error"
                        )

                    # Luk browser
                    await session.close()

                    # Stop processen
                    raise

    finally:
        # ----------------------------------------------------
        # SIKKER OPRYDNING
        # ----------------------------------------------------
        await session.close()

        logger.info(
            "Browser session lukket"
        )


# ------------------------------------------------------------
# MAIN ENTRY POINT
# ------------------------------------------------------------
if __name__ == "__main__":

    # --------------------------------------------------------
    # CLI FLAGS
    # --------------------------------------------------------
    DEBUG = "--debug" in sys.argv
    QUEUE_MODE = "--queue" in sys.argv

    # --------------------------------------------------------
    # AUTOMATION SERVER
    # --------------------------------------------------------
    ats = AutomationServer.from_environment()
    workqueue = ats.workqueue()

    # --------------------------------------------------------
    # QUEUE-MODE
    # --------------------------------------------------------
    if QUEUE_MODE:

        logger.info(
            "Starter populate_queue"
        )

        # VIGTIGT:
        # Vi sletter IKKE eksisterende NEW-items.
        #
        # workqueue.clear_workqueue(WorkItemStatus.NEW)

        asyncio.run(
            populate_queue(
                workqueue=workqueue,
                debug=DEBUG,
            )
        )

        logger.info(
            "Populate queue afsluttet"
        )

        sys.exit(0)

    # --------------------------------------------------------
    # PROCESS-MODE
    # --------------------------------------------------------
    logger.info(
        "Starter process_workqueue"
    )

    asyncio.run(
        process_workqueue(
            workqueue=workqueue,
            debug=DEBUG,
        )
    )