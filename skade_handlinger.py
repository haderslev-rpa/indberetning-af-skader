"""Insubiz-skadeforløb med ATS-checkpoints og SharePoint-bilag."""
from __future__ import annotations
import asyncio
import json
import logging
import re
from datetime import date
from q_haderslev_vbo.automation_server.ats_update_item_data import update_item_data
from q_insubiz.api_client import create_api_client
from q_insubiz.functionality.koeretoejer import KOERETOEJER_LISTE, hent_koeretoej_via_id
from q_insubiz.functionality.opret_skade import (
    opret_skadekladde, opdater_skadekladde, opdater_skadepart,
    find_skadeparter, upload_skadebillede, faerdiggoer_skade,
)
from sharepoint_billeder import SharePointBilleder
from configuration import INSUBIZ_CLAIM_GROUP_ID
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
        value = parsed if isinstance(parsed, (dict, list)) else re.findall(r"https?://[^\s,;]+", value)
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        raise ValueError("Uventet format for Forms-billedfelt")
    urls = [v if isinstance(v, str) else v.get("link") or v.get("url") for v in value]
    if any(not isinstance(v, str) or not v.startswith("https://") for v in urls):
        raise ValueError("Ugyldigt billedlink")
    if len(urls) != len(set(urls)):
        raise ValueError("Dublerede billedlinks")
    return urls

async def _opslag(api_client, box):
    nummerplade = re.sub(r"[^A-Z0-9]", "", str(box.get("registreringsnummer") or "").upper())
    if not nummerplade:
        raise RuntimeError("Registreringsnummer mangler")
    koeretoejer = await KOERETOEJER_LISTE(
        api_client=api_client, customer_id=0, show_tree_data=False,
        active_only=False, columns=["Registration", "ChassisNumber", "Id"],
    )
    matches = [k for k in koeretoejer if re.sub(r"[^A-Z0-9]", "", str(k.get("Reg.nr.") or k.get("Registration") or "").upper()) == nummerplade]
    if len(matches) != 1:
        raise RuntimeError(f"Forventede ét køretøj for {nummerplade}; fandt {len(matches)}")
    kid = matches[0].get("Id") or matches[0].get("id")
    if not kid:
        raise RuntimeError("Køretøjs-ID mangler")
    bil = await hent_koeretoej_via_id(api_client=api_client, koeretoej_id=kid)
    if re.sub(r"[^A-Z0-9]", "", str(bil.get("registration") or "").upper()) != nummerplade:
        raise RuntimeError("Køretøjets registrering matcher ikke Forms")
    type_data, undertype = await hent_skadetype(api_client, str(box.get("haendelsestype") or ""))
    return bil, type_data, undertype

async def hent_skadetype(api_client, haendelsestype):
    navn = haendelsestype.strip().casefold()
    if not navn:
        raise RuntimeError("Hændelsestype mangler")
    typer = await api_client.get("/Classification/GetIncidentTypes", params={"claimGroupId": INSUBIZ_CLAIM_GROUP_ID})
    if not isinstance(typer, list):
        raise RuntimeError("Uventet skadetyperespons")
    matches = [(t, u) for t in typer for u in t.get("subTypes", []) if str(u.get("name") or "").strip().casefold() == navn]
    if len(matches) != 1:
        raise RuntimeError(f"Forventede én undertype for {haendelsestype!r}; fandt {len(matches)}")
    return matches[0]

async def _bilag(api, kladde_id):
    response = await api.get("/incidentCreate/getDirectory", params={"incidentId": kladde_id, "directoryId": 0})
    if not isinstance(response, dict) or not isinstance(response.get("documents"), list):
        raise RuntimeError("Insubiz returnerede ingen gyldig dokumentliste")
    return response["documents"]

def _find_bilag(dokumenter, filnavn, kladde_id):
    matches = [d for d in dokumenter if isinstance(d, dict) and d.get("title") == filnavn and isinstance(d.get("ibObject"), dict) and d["ibObject"].get("id") == kladde_id]
    if len(matches) != 1 or not matches[0].get("id"):
        raise RuntimeError(f"Bilag {filnavn!r} kunne ikke verificeres entydigt")
    logger.info("Bilag verificeret: %s, dokument-ID=%s", filnavn, matches[0]["id"])
    return matches[0]

async def indberet_skade(item):
    box = item.data.setdefault("box", {})
    insubiz = box.setdefault("insubiz", {})
    urls = _links(box.get("billeder_af_skaden"))
    if "forventede_billeder" not in insubiz:
        insubiz["forventede_billeder"] = urls
        _gem(item)
    elif insubiz["forventede_billeder"] != urls:
        raise RuntimeError("Forms-billedlisten er ændret")
    api = create_api_client()
    sharepoint = None
    try:
        bil, type_data, undertype = await _opslag(api, box)
        if not insubiz.get("kladde_id"):
            skadedato = str(box.get("skadesdato") or "")[:10]
            date.fromisoformat(skadedato)
            if insubiz.get("kladde_oprettelse_forsogt"):
                raise RuntimeError("Kladdeoprettelse uafklaret")
            insubiz["kladde_oprettelse_forsogt"] = True
            _gem(item)
            kladde = await opret_skadekladde(api, objekt=bil, type_data=type_data, undertype=undertype, skadedato=skadedato, skadestidspunkt=str(box.get("skadestidspunkt") or ""), skadested=str(box.get("skadessted") or ""), skadegruppe_id=INSUBIZ_CLAIM_GROUP_ID)
            insubiz["kladde_id"] = kladde["id"]
            insubiz["last_editing"] = kladde["lastEditing"]
            insubiz["parter"] = {str(k): {"id": v["id"], "lastEditing": v["lastEditing"]} for k, v in find_skadeparter(kladde).items()}
            _gem(item)
        kid = insubiz["kladde_id"]
        if not insubiz.get("felter_gemt"):
            if insubiz.get("felter_forsogt"):
                raise RuntimeError("Skadefelter har uafklaret opdatering")
            insubiz["felter_forsogt"] = True
            _gem(item)
            response = await opdater_skadekladde(api, kladde_id=kid, last_editing=insubiz["last_editing"], felter={"incidentDescription": str(box.get("beskrivelse_af_skaden") or ""), "incidentExtent": str(box.get("beskadiget_genstand") or "")})
            insubiz["last_editing"] = response["lastEditing"]
            insubiz["felter_gemt"] = True
            _gem(item)
        for type_id, label, felter in (
            (5, "foerer", {"name": box.get("navn"), "email": box.get("mail")}),
            (6, "modpart", {"name": box.get("modpart_navn"), "email": box.get("modpart_email"), "phoneNumber": box.get("modpart_telefonnummer"), "registrationNumber": box.get("modparts_registreringsnummer")}),
            (7, "vidne", {"name": box.get("vidne_navn"), "email": box.get("vidne_email"), "phoneNumber": box.get("vidne_telefonnummer")}),
        ):
            if not felter.get("name") or insubiz.get(label + "_gemt"):
                continue
            part = insubiz.get("parter", {}).get(str(type_id))
            if not part:
                raise RuntimeError(f"Personpost {type_id} mangler")
            if insubiz.get(label + "_forsogt"):
                raise RuntimeError(f"Opdatering af {label} er uafklaret")
            insubiz[label + "_forsogt"] = True
            _gem(item)
            response = await opdater_skadepart(api, kladde_id=kid, personpost_id=part["id"], last_editing=part["lastEditing"], felter={k: str(v) for k, v in felter.items() if v})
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
            entry.update({"item_id": image.item_id, "drive_id": image.drive_id, "etag": image.etag, "sha256": image.sha256, "filnavn": image.filnavn})
            _gem(item)
            docs = await _bilag(api, kid)
            try:
                doc = _find_bilag(docs, image.filnavn, kid)
            except RuntimeError:
                if entry.get("upload_forsogt"):
                    raise RuntimeError("Tidligere billedupload er uafklaret")
                entry["upload_forsogt"] = True
                _gem(item)
                await upload_skadebillede(api, kladde_id=kid, filnavn=image.filnavn, filindhold=image.indhold)
                doc = _find_bilag(await _bilag(api, kid), image.filnavn, kid)
            entry["dokument_id"] = doc["id"]
            entry["verificeret"] = True
            _gem(item)
        if not all(billeder.get(url, {}).get("verificeret") for url in urls):
            raise RuntimeError("Ikke alle billeder er verificeret")
        insubiz["alle_billeder_verificeret"] = True
        _gem(item)
        if not insubiz.get("skadenummer"):
            if insubiz.get("finalize_forsogt"):
                raise RuntimeError("Færdiggørelse uafklaret")
            insubiz["finalize_forsogt"] = True
            _gem(item)
            response = await faerdiggoer_skade(api, kladde_id=kid)
            insubiz["skadenummer"] = response["incidentNumberInternal"]
            _gem(item)
        for url in urls:
            entry = billeder[url]
            if entry.get("slettet"):
                continue
            if entry.get("sletning_forsogt"):
                raise RuntimeError("SharePoint-sletning uafklaret")
            image = await asyncio.to_thread(sharepoint.hent, url)
            if image.item_id != entry["item_id"] or image.etag != entry["etag"] or image.sha256 != entry["sha256"]:
                raise RuntimeError("SharePoint-billedet er ændret")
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
