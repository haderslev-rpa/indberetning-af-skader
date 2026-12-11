"""Afgrænset Insubiz-handlingsmodul for én Forms-besvarelse.

Indtil dynamisk køretøjsopslag, undertypeopslag og SharePoint-billeder er
verificeret, opretter modulet højst en kladde og færdiggør aldrig.
"""
from __future__ import annotations

import json
import logging
from datetime import date
from typing import Any

from q_insubiz.api_client import create_api_client
from q_insubiz.functionality.opret_skade import (
    opret_skadekladde,
    opdater_skadekladde,
    find_skadeparter,
    opdater_skadepart,
)
from q_haderslev_vbo.automation_server.ats_update_item_data import update_item_data
from configuration import (
    INSUBIZ_OPRET_KLADDE, INSUBIZ_OBJECT_JSON,
    INSUBIZ_TYPE_JSON, INSUBIZ_SUBTYPE_JSON,
)

logger = logging.getLogger(__name__)


def _indstilling(raw: str, navn: str) -> dict[str, Any]:
    if not raw:
        raise RuntimeError(f"{navn} er ikke konfigureret. Ingen skade oprettes.")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError(f"{navn} skal være et JSON-objekt")
    return value


def _gem(item, box: dict[str, Any]) -> None:
    item.data["box"] = box
    update_item_data(item.data, item=item)
    item.update(item.data)


async def opret_og_udfyld_kladde(item) -> bool:
    """Opret/genbrug kladde, udfyld skadefelter og gem checkpoints.

    True betyder, at kladde og felter er gemt. Der sker INGEN færdiggørelse.
    """
    box = item.data.setdefault("box", {})
    insubiz = box.setdefault("insubiz", {})
    if insubiz.get("kladde_udfyldt"):
        return True

    if not INSUBIZ_OPRET_KLADDE and not insubiz.get("kladde_id"):
        raise RuntimeError("INSUBIZ_OPRET_KLADDE=false. Ingen skade oprettet.")

    # Disse opslagsdata er kun en midlertidig, eksplicit konfiguration.
    # Afvis nummerplader, som ikke stemmer med den konkrete Forms-besvarelse.
    objekt = _indstilling(INSUBIZ_OBJECT_JSON, "INSUBIZ_OBJECT_JSON")
    nummerplade = str(box.get("registreringsnummer") or "").replace(" ", "").upper()
    registrering = str(objekt.get("registration") or "").replace(" ", "").upper()
    if not nummerplade or nummerplade != registrering:
        raise RuntimeError(
            f"Forms-nummerplade {nummerplade!r} matcher ikke Insubiz-objektet "
            f"{registrering!r}. Ingen skade oprettes."
        )
    type_data = _indstilling(INSUBIZ_TYPE_JSON, "INSUBIZ_TYPE_JSON")
    undertype = _indstilling(INSUBIZ_SUBTYPE_JSON, "INSUBIZ_SUBTYPE_JSON")
    haendelse = str(box.get("haendelsestype") or "").strip().casefold()
    if not haendelse or haendelse != str(undertype.get("name") or undertype.get("text") or "").strip().casefold():
        raise RuntimeError("Forms-hændelsestype matcher ikke den valgte Insubiz-undertype.")

    if box.get("billeder_af_skaden"):
        raise RuntimeError(
            "Forms har billedbilag. SharePoint-billedhentning er endnu ikke "
            "verificeret. Ingen kladde oprettes eller færdiggøres."
        )

    api_client = create_api_client()
    try:
        if not insubiz.get("kladde_id"):
            skadedato = str(box.get("skadesdato") or "")[:10]
            date.fromisoformat(skadedato)
            kladde = await opret_skadekladde(
                api_client,
                objekt=objekt,
                type_data=type_data,
                undertype=undertype,
                skadedato=skadedato,
                skadestidspunkt=str(box.get("skadestidspunkt") or ""),
                skadested=str(box.get("skadessted") or ""),
            )
            insubiz["kladde_id"] = kladde["id"]
            insubiz["last_editing"] = kladde["lastEditing"]
            insubiz["skadeparter"] = {
                str(key): {"id": part["id"], "lastEditing": part["lastEditing"]}
                for key, part in find_skadeparter(kladde).items()
            }
            _gem(item, box)  # Checkpoint straks efter POST
            logger.info("Kladde %s oprettet og gemt", kladde["id"])

        if not insubiz.get("skadefelter_opdateret"):
            resultat = await opdater_skadekladde(
                api_client,
                kladde_id=insubiz["kladde_id"],
                last_editing=insubiz["last_editing"],
                felter={
                    "incidentDescription": str(box.get("beskrivelse_af_skaden") or ""),
                    "incidentExtent": str(box.get("beskadiget_genstand") or ""),
                },
            )
            insubiz["last_editing"] = resultat["lastEditing"]
            insubiz["skadefelter_opdateret"] = True
            _gem(item, box)

        # Forms har ikke alle adressefelter fra den manuelle Insubiz-test.
        # Vi gemmer derfor kun navne og kendte kontaktfelter.
        for type_id, prefix in ((5, ""), (6, "modpart_"), (7, "vidne_")):
            checkpoint = f"part_{type_id}_opdateret"
            if insubiz.get(checkpoint):
                continue
            part = insubiz.get("skadeparter", {}).get(str(type_id))
            navn = box.get("navn" if type_id == 5 else prefix + "navn")
            if not part or not navn:
                continue
            felter = {"name": str(navn)}
            email = box.get("mail" if type_id == 5 else prefix + "email")
            telefon = box.get(prefix + "telefonnummer") if type_id != 5 else None
            if email:
                felter["email"] = str(email)
            if telefon:
                felter["phoneNumber"] = str(telefon)
            svar = await opdater_skadepart(
                api_client,
                kladde_id=insubiz["kladde_id"],
                personpost_id=part["id"],
                last_editing=part["lastEditing"],
                felter=felter,
            )
            part["lastEditing"] = svar["lastEditing"]
            insubiz[checkpoint] = True
            _gem(item, box)

        insubiz["kladde_udfyldt"] = True
        _gem(item, box)
        return True
    finally:
        await api_client.close()
