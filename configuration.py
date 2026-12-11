"""Konfiguration til Indberetning af skade. Ingen proceslogik."""
import os
from dotenv import load_dotenv

load_dotenv()
MS_LOGIN_EMAIL = os.getenv("MS_LOGIN_EMAIL", "")
MS_LOGIN_PASSWORD = os.getenv("MS_LOGIN_PASSWORD", "")
FORMS_URL = "https://forms.cloud.microsoft/Pages/DesignPageV2.aspx?prevorigin=shell&origin=NeoPortalPage&subpage=design&id=IndUjnNJHU-0L9g_8zdJMnqjY9JJ95xLh4-u49RxCz9UM1RWWjdLNkFRNU9ZUkk4R05JNjhGMTFQWSQlQCN0PWcu&analysis=true"
FORMS_LOGIN_CREDENTIAL_NAME = None
EXCEL_SHARE_URL = "https://haderslevdk.sharepoint.com/:x:/r/sites/Automatisering/_layouts/15/Doc.aspx?sourcedoc=%7B4B61203C-69DE-4054-AC6D-E5F988ED8D36%7D&file=Indberetning%20af%20skade.xlsx&action=edit&mobileredirect=true&wdMsFormsCorrelationId=b1e83842-e31d-4462-a606-57b349c16270"
EXCEL_CREDENTIAL_NAME = "API_SHAREPOINT"
EXCEL_SHEET_NAME = "Sheet1"
EXCEL_ID_COLUMN = "ID"
FORMS_SYNC_TIMEOUT_MS = 120_000
FORMS_SYNC_POLL_SECONDS = 3.0
REFERENCE_PREFIX = "indberetning-af-skade"
GRAPH_URL = "https://graph.microsoft.com/v1.0"
SHAREPOINT_HOST = "haderslevdk.sharepoint.com"
SHAREPOINT_SITE = "/sites/Automatisering"
SHAREPOINT_LIBRARY = "Dokumenter"
SHAREPOINT_FOLDER = "Apps/Microsoft Forms/Indberetning af skade/Upload billeder af skaden"
SHAREPOINT_CREDENTIAL = "API_SHAREPOINT"
HTTP_TIMEOUT = 60
# Kontrollerede opslagsdata. Ingen EN36267 eller andre test-ID'er som standard.
INSUBIZ_VEHICLES_JSON = os.getenv("INSUBIZ_VEHICLES_JSON", "{}")
INSUBIZ_TYPES_JSON = os.getenv("INSUBIZ_TYPES_JSON", "{}")
INSUBIZ_CLAIM_GROUP_ID = 2
INSUBIZ_CREATE_ENABLED = os.getenv("INSUBIZ_CREATE_ENABLED", "false").lower() == "true"
INSUBIZ_FINALIZE_ENABLED = os.getenv("INSUBIZ_FINALIZE_ENABLED", "false").lower() == "true"
SHAREPOINT_DELETE_ENABLED = os.getenv("SHAREPOINT_DELETE_ENABLED", "false").lower() == "true"
