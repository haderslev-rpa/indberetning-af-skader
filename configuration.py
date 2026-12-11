"""Indstillinger for Indberetning af skade."""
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
EXCEL_ID_COLUMN = "Id"
FORMS_SYNC_TIMEOUT_MS = 120_000
FORMS_SYNC_POLL_SECONDS = 3.0
REFERENCE_PREFIX = "indberetning-af-skade"

# Produktionsspærre: intet API-kald der ændrer Insubiz uden bevidst aktivering.
INSUBIZ_OPRET_KLADDE = os.getenv("INSUBIZ_OPRET_KLADDE", "false").lower() == "true"
INSUBIZ_FAERDIGGOER = False  # Afventer verificeret billedhentning og opslag.
INSUBIZ_OBJECT_JSON = os.getenv("INSUBIZ_OBJECT_JSON", "")
INSUBIZ_TYPE_JSON = os.getenv("INSUBIZ_TYPE_JSON", "")
INSUBIZ_SUBTYPE_JSON = os.getenv("INSUBIZ_SUBTYPE_JSON", "")
