"""Insubiz-skadeforløb med checkpoints i ATS og SharePoint-bilag.

Kladde og bilag må ikke genoprettes blindt efter uafklaret POST-resultat.
Kun state i behandel.py markerer den samlede gennemførsel.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import date

from q_haderslev_vbo.automation_server.ats_update_item_data import update_item_data
from q_insubiz.api_client import create_api_client
from q_insubiz.functionality.opret_skade import (
    opret_skadekladde, opdater_skadekladde, opdater_skadepart,
    find_skadeparter, upload_skadebillede, faerdiggoer_skade,
)
from sharepoint_billeder import SharePointBilleder
from configuration import (
    INSUBIZ_VEHICLES_JSON, INSUBIZ_TYPES_JSON, INSUBIZ_CLAIM_GROUP_ID,
    INSUBIZ_CREATE_ENABLED, INSUBIZ_FINALIZE_ENABLED, SHAREPOINT_DELETE_ENABLED,
)

logger = logging.getLogger(__name__)


def _gem(item):
    update_item_data(item.data, item=item)
    item.update(item.data)


def _links(value):
    if not value:
        return []
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError:
            parsed = None
        if isinstance(parsed, (dict, list)):
            value = parsed
        else:
            value = re.findall(r"https?://[^\s,;]+", value)
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        raise ValueError("Uventet format for Forms-billedfelt")
    urls = [v if isinstance(v, str) else v.get("link") or v.get("url") for v in value]
    if any(not isinstance(v, str) or not v.startswith("https://") for v in urls):
        raise ValueError("Forms-billedfelt indeholder et ugyldigt link")
    if len(urls) != len(set(urls)):
        raise ValueError("Forms-billedfelt indeholder dubletter")
    return urls


def _opslag(box):
    nummerplade = re.sub(r"\s+", "", str(box.get("registreringsnummer") or "")).upper()
    haendelse = str(box.get("haendelsestype") or "").strip()
    biler = json.loads(INSUBIZ_VEHICLES_JSON)
    typer = json.loads(INSUBIZ_TYPES_JSON)
    bil = biler.get(nummerplade)
    typeopslag = typer.get(haendelse)
    if not bil or not typeopslag:
        raise RuntimeError(
            f"Insubiz-opslag mangler for nummerplade {nummerplade!r} eller hændelse {haendelse!r}. "
            "Ingen ny kladde oprettes."
        )
    if re.sub(r"\s+", "", str(bil.get("registration") or "")).upper() != nummerplade:
        raise RuntimeError("Køretøjsopslaget matcher ikke Forms-nummerpladen")
    if not isinstance(typeopslag.get("type"), dict) or not isinstance(typeopslag.get("subType"), dict):
        raise RuntimeError("Insubiz-typeopslaget mangler type eller subType")
    return bil, typeopslag["type"], typeopslag["subType"]


async def _bilag(api, kladde_id):
    response = await api.get("/incidentCreate/getDirectory", params={"incidentId": kladde_id, "directoryId": 0})
    if isinstance(response, list):
        return response
    if isinstance(response, dict):
        for key in ("files", "documents", "items", "data"):
            if isinstance(response.get(key), list):
                return response[key]
    raise RuntimeError("Ukendt Insubiz-dokumentrespons. Stop før færdiggørelse og sletning")


def _find_bilag(dokumenter, filnavn):
    match = [d for d in dokumenter if isinstance(d, dict) and
             (d.get("name") == filnavn or d.get("fileName") == filnavn or d.get("filename") == filnavn)]
    if len(match) != 1 or not (match[0].get("id") or match[0].get("documentId")):
        raise RuntimeError(f"Bilag {filnavn!r} kunne ikke verificeres entydigt")
    return match[0]


async def indberet_skade(item):
    box = item.data.setdefault("box", {})
    insubiz = box.setdefault("insubiz", {})
    urls = _links(box.get("billeder_af_skaden"))
    bil, type_data, undertype = _opslag(box)
    if "forventede_billeder" not in insubiz:
        insubiz["forventede_billeder"] = urls
        _gem(item)
    elif insubiz["forventede_billeder"] != urls:
        raise RuntimeError("Forms-billedlisten er ændret siden første behandling")

    if not insubiz.get("kladde_id") and not INSUBIZ_CREATE_ENABLED:
        raise RuntimeError("INSUBIZ_CREATE_ENABLED=false; oprettelse er ikke aktiveret")
    api = create_api_client()
    sharepoint = None
    try:
        if not insubiz.get("kladde_id"):
            skadedato = str(box.get("skadesdato") or "")[:10]
            date.fromisoformat(skadedato)
            if insubiz.get("kladde_oprettelse_forsogt"):
                raise RuntimeError("Kladdeoprettelse er uafklaret. Undersøg Insubiz før genkørsel")
            insubiz["kladde_oprettelse_forsogt"] = True
            _gem(item)
            kladde = await opret_skadekladde(
                api, objekt=bil, type_data=type_data, undertype=undertype,
                skadedato=skadedato, skadestidspunkt=str(box.get("skadestidspunkt") or ""),
                skadested=str(box.get("skadessted") or ""), skadegruppe_id=INSUBIZ_CLAIM_GROUP_ID,
            )
            insubiz["kladde_id"] = kladde["id"]
            insubiz["last_editing"] = kladde["lastEditing"]
            insubiz["parter"] = {str(k): {"id": v["id"], "lastEditing": v["lastEditing"]}
                                  for k, v in find_skadeparter(kladde).items()}
            _gem(item)
        kid = insubiz["kladde_id"]
        if not insubiz.get("felter_gemt"):
            if insubiz.get("felter_forsogt"):
                raise RuntimeError("Skadefelter har uafklaret opdatering")
            insubiz["felter_forsogt"] = True
            _gem(item)
            response = await opdater_skadekladde(
                api, kladde_id=kid, last_editing=insubiz["last_editing"],
                felter={"incidentDescription": str(box.get("beskrivelse_af_skaden") or ""),
                        "incidentExtent": str(box.get("beskadiget_genstand") or "")},
            )
            insubiz["last_editing"] = response["lastEditing"]
            insubiz["felter_gemt"] = True
            _gem(item)

        for type_id, label, felter in (
            (5, "foerer", {"name": box.get("navn"), "email": box.get("mail")}),
            (6, "modpart", {"name": box.get("modpart_navn"), "email": box.get("modpart_email"),
                             "phoneNumber": box.get("modpart_telefonnummer"),
                             "registrationNumber": box.get("modparts_registreringsnummer")}),
            (7, "vidne", {"name": box.get("vidne_navn"), "email": box.get("vidne_email"),
                            "phoneNumber": box.get("vidne_telefonnummer")}),
        ):
            if not felter.get("name") or insubiz.get(label + "_gemt"):
                continue
            part = insubiz.get("parter", {}).get(str(type_id))
            if not part:
                raise RuntimeError(f"Personpost {type_id} findes ikke i kladden")
            if insubiz.get(label + "_forsogt"):
                raise RuntimeError(f"Opdatering af {label} er uafklaret")
            insubiz[label + "_forsogt"] = True
            _gem(item)
            response = await opdater_skadepart(
                api, kladde_id=kid, personpost_id=part["id"],
                last_editing=part["lastEditing"],
                felter={k: str(v) for k, v in felter.items() if v},
            )
            part["lastEditing"] = response["lastEditing"]
            insubiz[label + "_gemt"] = True
            _gem(item)

        billeder = insubiz.setdefault("billeder", {})
        if urls:
            sharepoint = await asyncio.to_thread(SharePointBilleder)
        for url in urls:
            entry = billeder.setdefault(url, {})
            if entry.get("verificeret"):
                continue
            image = await asyncio.to_thread(sharepoint.hent, url)
            entry.update({"item_id": image.item_id, "drive_id": image.drive_id,
                          "etag": image.etag, "sha256": image.sha256, "filnavn": image.filnavn})
            _gem(item)
            docs = await _bilag(api, kid)
            try:
                doc = _find_bilag(docs, image.filnavn)
            except RuntimeError:
                if entry.get("upload_forsogt"):
                    raise RuntimeError("Tidligere billedupload er uafklaret")
                entry["upload_forsogt"] = True
                _gem(item)
                await upload_skadebillede(api, kladde_id=kid,
                                          filnavn=image.filnavn, filindhold=image.indhold)
                doc = _find_bilag(await _bilag(api, kid), image.filnavn)
            entry["dokument_id"] = doc.get("id") or doc.get("documentId")
            entry["verificeret"] = True
            _gem(item)
        if not all(billeder.get(url, {}).get("verificeret") for url in urls):
            raise RuntimeError("Ikke alle billeder er verificeret")
        insubiz["alle_billeder_verificeret"] = True
        _gem(item)

        if not insubiz.get("skadenummer"):
            if not INSUBIZ_FINALIZE_ENABLED:
                raise RuntimeError("INSUBIZ_FINALIZE_ENABLED=false; færdiggørelse ikke aktiveret")
            if insubiz.get("finalize_forsogt"):
                raise RuntimeError("Færdiggørelse uafklaret; undersøg Insubiz før genkørsel")
            insubiz["finalize_forsogt"] = True
            _gem(item)
            response = await faerdiggoer_skade(api, kladde_id=kid)
            insubiz["skadenummer"] = response["incidentNumberInternal"]
            _gem(item)

        if urls and not SHAREPOINT_DELETE_ENABLED:
            raise RuntimeError("SHAREPOINT_DELETE_ENABLED=false; originalbilleder bevares")
        for url in urls:
            entry = billeder[url]
            if entry.get("slettet"):
                continue
            if entry.get("sletning_forsogt"):
                raise RuntimeError("SharePoint-sletning er uafklaret. Kontrollér filen manuelt før genkørsel")
            image = await asyncio.to_thread(sharepoint.hent, url)
            if (image.item_id != entry["item_id"] or image.etag != entry["etag"]
                    or image.sha256 != entry["sha256"]):
                raise RuntimeError("SharePoint-billedet er ændret; intet slettes")
            entry["sletning_forsogt"] = True
            _gem(item)
            await asyncio.to_thread(sharepoint.slet, image)
            entry["slettet"] = True
            _gem(item)
        insubiz["sharepoint_billeder_slettet"] = True
        _gem(item)
        return True
    finally:
        if sharepoint is not None:
            await asyncio.to_thread(sharepoint.luk)
        await api.close()
