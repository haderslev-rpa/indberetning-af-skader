# Indberetning af skader

## Beskrivelse af robotten

Robotten automatiserer indberetningen af køretøjsskader i Insubiz
for Haderslev Kommune.

Medarbejdere indberetter skader via en Microsoft Forms-formular,
hvorefter robotten overfører skadeoplysninger og eventuelle
billeder til Insubiz.

Formålet med robotten er at reducere den manuelle sagsbehandling,
undgå dobbeltregistrering og sikre en ensartet registrering af
skader i Insubiz.

## Procesbeskrivelse

### Hentning af skadeindberetninger (Producer)

- Åbner Microsoft Forms.
- Synkroniserer besvarelser med den tilknyttede Excel-fil.
- Henter skadeindberetningerne.
- Kontrollerer, om indberetningerne allerede findes i Automation Server.
- Opretter et work item for hver ny skadeindberetning.

### Behandling af skadeindberetninger (Worker)

- Henter et work item fra Automation Server.
- Logger ind i Insubiz.
- Finder køretøjet ud fra det indberettede registreringsnummer.
- Finder den relevante skadetype og undertype i Insubiz.
- Opretter en skadekladde.
- Udfylder skadesanmeldelsen med oplysninger fra indberetningen:
  - Skadedato.
  - Skadestidspunkt.
  - Skadested.
  - Beskrivelse af skaden.
  - Skadens omfang.
  - Oplysninger om fører.
  - Oplysninger om eventuel modpart.
  - Oplysninger om eventuelle vidner.
- Henter eventuelle billeder fra SharePoint direkte i hukommelsen.
- Vedhæfter billederne til skaden i Insubiz.
- Kontrollerer, at billederne er vedhæftet.
- Færdiggør skadesanmeldelsen.
- Gemmer skadenummeret i Automation Server.
- Sletter de tilhørende billeder fra SharePoint.
- Registrerer staten "1.0 Skade indberettet i Insubiz".
- Afslutter work itemet.

## Procesdiagram

```mermaid
flowchart TD
    A[Indberetning i Microsoft Forms]
    B[Hent skadeindberetninger]
    C[Opret work items i Automation Server]
    D[Find køretøj og skadetype i Insubiz]
    E[Opret og udfyld skadekladde]
    F{Er der billeder?}
    G[Hent billeder fra SharePoint]
    H[Vedhæft og verificer billeder]
    I[Færdiggør skadesanmeldelse]
    J[Gem skadenummer]
    K[Slet eventuelle billeder fra SharePoint]
    L[1.0 Skade indberettet i Insubiz]
    M[Afslut work item]

    A --> B --> C --> D --> E --> F
    F -- Ja --> G --> H --> I
    F -- Nej --> I
    I --> J --> K --> L --> M

    style A fill:#0078D4,color:#fff
    style C fill:#605E5C,color:#fff
    style I fill:#0078D4,color:#fff
    style L fill:#107C10,color:#fff
    style M fill:#107C10,color:#fff
```

## Systemer

Robotten arbejder med følgende systemer:

- Microsoft Forms
- Microsoft Excel Online
- Microsoft SharePoint
- Insubiz
- Automation Server

## States

| State | Beskrivelse |
| --- | --- |
| 1.0 Skade indberettet i Insubiz | Skaden er færdiggjort, eventuelle billeder er vedhæftet og verificeret, skadenummeret er gemt, og de originale billeder er slettet fra SharePoint. |

## Fejlhåndtering

- Robotten gemmer løbende oplysninger om skadeoprettelsen i Automation Server.
- Ved genkørsel anvendes eksisterende checkpoints for at undgå dubletter.
- Billeder slettes først fra SharePoint, når skaden er færdiggjort,
  og billederne er verificeret i Insubiz.
- Ved fejl registreres den afsluttende state ikke.

## Kørsel

### Producer

```bash
uv run python main.py --queue --debug
```

### Worker

```bash
uv run python main.py --debug
```