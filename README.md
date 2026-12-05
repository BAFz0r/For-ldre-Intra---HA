# ForældreIntra til Home Assistant

Denne pakke er en Python 3/Home Assistant-tilpasning af `svalgaard/fskintra`. Den sender ikke SMTP-mail. Det indhold, som originalen oprettede som mails, gemmes i Home Assistants `.storage` og vises gennem sensorer.

## Installation

1. Pak ZIP-filen ud.
2. Kopiér mappen `custom_components/fskintra` til `/config/custom_components/fskintra`.
3. Genstart Home Assistant.
4. Gå til **Indstillinger > Enheder og tjenester > Tilføj integration**.
5. Søg efter **ForældreIntra**.
6. Indtast skolens værtsnavn, brugernavn, adgangskode og login-type.

## Dashboard

Åbn et dashboard, vælg **Rediger > Tilføj kort > Manuel**, og indsæt indholdet fra `dashboard.yaml`. Kontrollér entity-id'erne efter installation. Home Assistant kan tilføje et suffiks, hvis navnene allerede findes.

## Data

- Alle beskeder gemmes vedvarende i `.storage/fskintra.messages.<entry-id>`.
- Sensoren **Gemte beskeder** viser antallet og de seneste 10 beskeder som attributter.
- Sensoren **Seneste besked** viser titel, afsender, dato, HTML og vedhæftningslinks.
- Standardintervallet er 30 minutter.
- Standardopbevaring er 365 dage.
- Begge værdier kan ændres under integrationens indstillinger.
- Tjenesten `fskintra.clear_messages` rydder den lokale historik.

## Vigtigt

ForældreIntra er en ekstern webtjeneste uden et stabilt offentligt API. Hvis skolens login- eller HTML-sider er ændret, fremgår den berørte sektion under attributten `section_errors` på sensoren **Gemte beskeder** og i Home Assistant-loggen.
