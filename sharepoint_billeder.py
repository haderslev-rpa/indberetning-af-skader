"""Læs og slet præcist angivne Forms-billeder via Graph, uden lokale filer."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit, quote

import requests
from automation_server_client import AutomationServer, Credential
from configuration import (
    GRAPH_URL, SHAREPOINT_HOST, SHAREPOINT_SITE, SHAREPOINT_LIBRARY,
    SHAREPOINT_FOLDER, SHAREPOINT_CREDENTIAL, HTTP_TIMEOUT,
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
    def __init__(self):
        AutomationServer.from_environment()
        cred = Credential.get_credential(SHAREPOINT_CREDENTIAL)
        cfg = cred.data or {}
        response = requests.post(
            f"https://login.microsoftonline.com/{cfg['tenant_id']}/oauth2/v2.0/token",
            data={"grant_type": "client_credentials", "client_id": cfg["client_id"],
                  "client_secret": cred.password, "scope": "https://graph.microsoft.com/.default"},
            timeout=HTTP_TIMEOUT,
        )
        response.raise_for_status()
        self.session = requests.Session()
        self.session.headers["Authorization"] = "Bearer " + response.json()["access_token"]
        site = self._get(f"/sites/{SHAREPOINT_HOST}:{SHAREPOINT_SITE}")
        drives = self._get(f"/sites/{site['id']}/drives")["value"]
        matching = [d for d in drives if d["name"] == SHAREPOINT_LIBRARY]
        if len(matching) != 1:
            raise RuntimeError("Dokumentbiblioteket blev ikke identificeret entydigt")
        self.drive_id = matching[0]["id"]

    def _request(self, method, path, **kwargs):
        r = self.session.request(method, GRAPH_URL + path, timeout=HTTP_TIMEOUT, **kwargs)
        r.raise_for_status()
        return r

    def _get(self, path):
        return self._request("GET", path).json()

    def _path(self, url):
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc.lower() != SHAREPOINT_HOST:
            raise ValueError("Billedlinket peger ikke på det tilladte SharePoint-site")
        prefix = SHAREPOINT_SITE + "/Delte dokumenter/"
        path = unquote(parts.path)
        if not path.startswith(prefix):
            raise ValueError("Billedlinket ligger ikke i dokumentbiblioteket")
        relative = path[len(prefix):]
        folder = SHAREPOINT_FOLDER.rstrip("/") + "/"
        if not relative.startswith(folder) or PurePosixPath(relative).name in ("", ".", ".."):
            raise ValueError("Billedet ligger ikke i Forms-uploadmappen")
        if ".." in PurePosixPath(relative).parts:
            raise ValueError("Ugyldig billedsti")
        return relative

    def hent(self, url: str) -> SharePointBillede:
        relative = self._path(url)
        meta = self._get(f"/drives/{self.drive_id}/root:/{quote(relative, safe='/')}")
        if "file" not in meta or meta.get("name") != PurePosixPath(relative).name:
            raise RuntimeError("SharePoint-elementet er ikke den forventede fil")
        etag = meta.get("eTag")
        if not etag:
            raise RuntimeError("SharePoint-filens eTag mangler")
        item_id = meta["id"]
        data = self._request("GET", f"/drives/{self.drive_id}/items/{item_id}/content").content
        if not data or len(data) != meta.get("size"):
            raise RuntimeError("Billedet er tomt eller størrelsen matcher ikke")
        return SharePointBillede(self.drive_id, item_id, meta["name"], etag,
                                hashlib.sha256(data).hexdigest(), data)

    def slet(self, billede: SharePointBillede) -> None:
        if billede.drive_id != self.drive_id:
            raise ValueError("Forkert SharePoint-drive")
        path = f"/drives/{billede.drive_id}/items/{billede.item_id}"
        meta = self._get(path)
        if meta.get("eTag") != billede.etag or meta.get("name") != billede.filnavn:
            raise RuntimeError("SharePoint-filen er ændret. Sletning stoppet")
        self._request("DELETE", path, headers={"If-Match": billede.etag})
        check = self.session.get(GRAPH_URL + path, timeout=HTTP_TIMEOUT)
        if check.status_code != 404:
            raise RuntimeError(f"Sletning ikke bekræftet: HTTP {check.status_code}")

    def luk(self):
        self.session.close()
