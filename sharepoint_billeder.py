"""Hent og slet Forms-billeder fra SharePoint via Microsoft Graph.

Understøtter direkte fil-URL'er og SharePoint AllItems.aspx-links med id-parameter.
Billedindhold håndteres kun i hukommelsen. Sletning kræver samme ETag.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import parse_qs, quote, unquote, urlsplit

import requests
from automation_server_client import AutomationServer, Credential

from configuration import (
    GRAPH_URL,
    SHAREPOINT_HOST,
    SHAREPOINT_SITE,
    SHAREPOINT_LIBRARY,
    SHAREPOINT_FOLDER,
    SHAREPOINT_CREDENTIAL,
    HTTP_TIMEOUT,
)


@dataclass(frozen=True)
class SharePointBillede:
    drive_id: str
    item_id: str
    filnavn: str
    etag: str
    sha256: str
    indhold: bytes


class SharePointBilleder:
    def __init__(self) -> None:
        AutomationServer.from_environment()
        credential = Credential.get_credential(SHAREPOINT_CREDENTIAL)
        cfg = credential.data or {}

        token_response = requests.post(
            f"https://login.microsoftonline.com/{cfg['tenant_id']}/oauth2/v2.0/token",
            data={
                "grant_type": "client_credentials",
                "client_id": cfg["client_id"],
                "client_secret": credential.password,
                "scope": "https://graph.microsoft.com/.default",
            },
            timeout=HTTP_TIMEOUT,
        )
        token_response.raise_for_status()

        self.session = requests.Session()
        self.session.headers["Authorization"] = (
            "Bearer " + token_response.json()["access_token"]
        )

        site = self._get(f"/sites/{SHAREPOINT_HOST}:{SHAREPOINT_SITE}")
        drives = self._get(f"/sites/{site['id']}/drives")["value"]
        matching = [drive for drive in drives if drive.get("name") == SHAREPOINT_LIBRARY]
        if len(matching) != 1:
            raise RuntimeError("Dokumentbiblioteket blev ikke identificeret entydigt")
        self.drive_id = matching[0]["id"]

    def _request(self, method: str, path: str, **kwargs) -> requests.Response:
        response = self.session.request(
            method, GRAPH_URL + path, timeout=HTTP_TIMEOUT, **kwargs
        )
        response.raise_for_status()
        return response

    def _get(self, path: str) -> dict:
        return self._request("GET", path).json()

    def _path(self, url: str) -> str:
        """Returnér biblioteksrelativ sti fra direkte URL eller AllItems.aspx."""
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname != SHAREPOINT_HOST:
            raise ValueError("Billedlinket peger ikke på det tilladte SharePoint-site")

        if unquote(parts.path).lower().endswith("/forms/allitems.aspx"):
            values = parse_qs(parts.query).get("id", [])
            if len(values) != 1:
                raise ValueError("SharePoint-visningslinket mangler en entydig id-parameter")
            full_path = unquote(values[0])
        else:
            full_path = unquote(parts.path)

        prefix = SHAREPOINT_SITE + "/Delte dokumenter/"
        if not full_path.startswith(prefix):
            raise ValueError("Billedlinket ligger ikke i det forventede dokumentbibliotek")

        relative = full_path[len(prefix):]
        folder = SHAREPOINT_FOLDER.rstrip("/") + "/"
        if not relative.startswith(folder):
            raise ValueError("Billedet ligger ikke i den tilladte Forms-uploadmappe")

        path = PurePosixPath(relative)
        if ".." in path.parts or path.name in ("", ".", ".."):
            raise ValueError("Ugyldig billedsti")
        if len(path.parts) != len(PurePosixPath(folder).parts) + 1:
            raise ValueError("Billedet skal ligge direkte i Forms-uploadmappen")
        return relative

    def hent(self, url: str) -> SharePointBillede:
        relative = self._path(url)
        metadata = self._get(
            f"/drives/{self.drive_id}/root:/{quote(relative, safe='/')}"
        )
        if "file" not in metadata or metadata.get("name") != PurePosixPath(relative).name:
            raise RuntimeError("SharePoint-elementet er ikke den forventede fil")

        etag = metadata.get("eTag")
        if not etag:
            raise RuntimeError("SharePoint-filens ETag mangler")

        item_id = metadata["id"]
        content = self._request(
            "GET", f"/drives/{self.drive_id}/items/{item_id}/content"
        ).content
        if not content or len(content) != metadata.get("size"):
            raise RuntimeError("Billedet er tomt eller filstørrelsen matcher ikke")

        return SharePointBillede(
            drive_id=self.drive_id,
            item_id=item_id,
            filnavn=metadata["name"],
            etag=etag,
            sha256=hashlib.sha256(content).hexdigest(),
            indhold=content,
        )

    def slet(self, billede: SharePointBillede) -> None:
        if billede.drive_id != self.drive_id:
            raise ValueError("Forkert SharePoint-drive")

        path = f"/drives/{billede.drive_id}/items/{billede.item_id}"
        metadata = self._get(path)
        if metadata.get("eTag") != billede.etag or metadata.get("name") != billede.filnavn:
            raise RuntimeError("SharePoint-filen er ændret. Sletning stoppet")

        self._request("DELETE", path, headers={"If-Match": billede.etag})
        response = self.session.get(GRAPH_URL + path, timeout=HTTP_TIMEOUT)
        if response.status_code != 404:
            raise RuntimeError(f"Sletning ikke bekræftet: HTTP {response.status_code}")

    def luk(self) -> None:
        self.session.close()
