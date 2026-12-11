"""Én samlet state for skadeindberetning; main.py ejer browser og itemstatus."""
import logging
from q_haderslev_vbo.automation_server.ats_find_state import find_state
from q_haderslev_vbo.automation_server.ats_update_item_data import update_item_data
from skade_handlinger import indberet_skade

logger = logging.getLogger(__name__)


async def behandel_page(item, session, page):
    data = item.data

    class States:
        SKADE_INDBERETTET = "1.0 Skade indberettet i Insubiz"

    def mangler_state(state, step):
        if find_state(data, search_text=state):
            logger.info("[%s] Skip: state findes allerede", step)
            return False
        return True

    def set_state(state):
        update_item_data(data, item=item, state=state)

    def log_step(step, text):
        logger.info("[%s] %s", step, text)

    # ==========================================================
    step = "SKADE_INDBERETTET"
    # ==========================================================
    state = getattr(States, step)

    if mangler_state(state, step):
        log_step(step, "Start")
        if await indberet_skade(item):
            set_state(state)
            log_step(step, "Gennemført")
        else:
            raise RuntimeError("Skadeforløbet blev ikke gennemført; ingen state sat")
