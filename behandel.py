"""Worker for skadeindberetninger.

main.py ejer Playwright-sessionen. Insubiz-handlinger ligger i skade_handlinger.py.
"""
import logging

from q_haderslev_vbo.automation_server.ats_find_state import find_state
from q_haderslev_vbo.automation_server.ats_update_item_data import update_item_data
from skade_handlinger import opret_og_udfyld_kladde

logger = logging.getLogger(__name__)


async def behandel_page(item, session, page):
    data = item.data

    class States:
        OPRET_KLADDE = "1.0 Insubiz kladde udfyldt"
        # Billeder og færdiggørelse aktiveres først efter særskilt verifikation.

    def har_state(state):
        return find_state(data, search_text=state)

    def mangler_state(state):
        return not har_state(state)

    def set_state(state):
        update_item_data(data, item=item, state=state)

    def log_step(step, text):
        logger.info("[%s] %s", step, text)

    # ==========================================================
    step = "OPRET_KLADDE"
    # ==========================================================
    state = getattr(States, step)

    if mangler_state(state):
        log_step(step, "Start")
        gennemfoert = await opret_og_udfyld_kladde(item)
        if gennemfoert:
            set_state(state)
            log_step(step, "Kladde og understøttede felter gemt")

    # VIGTIGT: main.py kalder item.complete() når denne funktion returnerer.
    # Der må derfor ikke returneres normalt, før færdiggørelse er implementeret.
    raise RuntimeError(
        "Insubiz-kladden er kun udfyldt. Bilag, dynamiske opslag og "
        "færdiggørelse mangler. Work item må ikke markeres Completed."
    )
