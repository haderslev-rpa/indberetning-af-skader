"""Lokal læsetest af Insubiz-opslag. Opretter eller ændrer ingen skader.

Placering: indberetning-af-skader/test_insubiz_opslag.py
Kør fra projektroden: uv run python -m test_insubiz_opslag
"""

from __future__ import annotations

import asyncio
import json
import logging
import re

from dotenv import load_dotenv
from q_insubiz.api_client import create_api_client
from q_insubiz.functionality.koeretoejer import (
    KOERETOEJER_LISTE,
    hent_koeretoej_via_id,
)
from configuration import INSUBIZ_TYPES_JSON

load_dotenv()
logger = logging.getLogger(__name__)

NUMMERPLADE = "EH41398"
HAENDELSE = "Bakkeskade"


def normaliser(value: object) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


async def main() -> None:
    print("1. Import af Insubiz-funktioner: OK")

    api_client = create_api_client(debug=True)

    try:
        print(f"2. Søger efter nummerplade: {NUMMERPLADE}")

        koeretoejer = await KOERETOEJER_LISTE(
            api_client=api_client,
            customer_id=0,
            show_tree_data=False,
            active_only=False,
            columns=["Registration", "ChassisNumber", "Id"],
        )

        print(f"   Antal køretøjer: {len(koeretoejer)}")

        if koeretoejer:
            print(f"   Returnerede kolonner: {list(koeretoejer[0])}")

        matches = [
            row for row in koeretoejer
            if normaliser(
                row.get("Reg.nr.") or row.get("Registration")
            ) == normaliser(NUMMERPLADE)
        ]

        print(f"   Antal matches: {len(matches)}")

        if len(matches) != 1:
            raise RuntimeError(
                "Forventede præcis ét køretøj med denne nummerplade"
            )

        match = matches[0]
        koeretoej_id = match.get("Id") or match.get("id")

        print(
            f"   Matchet række: "
            f"{json.dumps(match, ensure_ascii=False, default=str)}"
        )

        if not koeretoej_id:
            raise RuntimeError(
                "Nummerpladen blev fundet, men eksporten indeholder "
                "ikke et køretøjs-ID. Det skal løses, før "
                "hent_koeretoej_via_id kan bruges."
            )

        bil = await hent_koeretoej_via_id(
            api_client=api_client,
            koeretoej_id=koeretoej_id,
        )

        if normaliser(bil.get("registration")) != normaliser(NUMMERPLADE):
            raise RuntimeError(
                "Det fulde køretøjs registrering matcher ikke"
            )

        print(
            f"   Fuldt køretøj fundet: "
            f"id={bil['id']}, registration={bil['registration']}"
        )

        print(f"3. Kontrollerer skadetype: {HAENDELSE}")

        typer = json.loads(INSUBIZ_TYPES_JSON)
        typeopslag = typer.get(HAENDELSE)

        if not isinstance(typeopslag, dict):
            print("   Bakkeskade mangler i INSUBIZ_TYPES_JSON")
            print(
                "   Forventet Insubiz-undertype fra tidligere "
                "API-request: id=5182"
            )
        else:
            print(f"   Type: {typeopslag.get('type')}")
            print(f"   Subtype: {typeopslag.get('subType')}")

        print(
            "Læsetest afsluttet. "
            "Ingen skader er oprettet eller ændret."
        )

    finally:
        await api_client.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())