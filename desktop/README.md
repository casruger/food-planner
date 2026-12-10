# Boodschappen-hulp (desktop)

Vergelijkt Albert Heijn en Picnic voor de eerstvolgende bezorgdag in een tijdvak dat je zelf kiest
(standaard maandag 08:00–17:00, aan te passen bij Instellingen)
(vrije momenten, productprijzen, bezorgkosten) en zet je boodschappenlijst klaar:

- **Picnic**: mandje leegmaken, producten erin, bezorgmoment kiezen. Jij drukt alleen nog op *Bestellen* in de Picnic-app.
- **AH**: producten in *Mijn lijst*. Jij kiest in de AH-app het moment en bestelt.

De lijst komt uit de Google Sheet die de maaltijdplanner-app op je telefoon bijhoudt.
Draait lokaal op je computer, omdat AH verzoeken vanaf Google-servers blokkeert.

## Installeren op een nieuwe computer (Windows)

1. **Python installeren** (3.10 of nieuwer), bv. via de Microsoft Store ("Python 3.12")
   of python.org (vink dan *Add python.exe to PATH* aan).
2. **Deze map downloaden**: op GitHub de repo openen → *Code* → *Download ZIP*, uitpakken,
   en de map `desktop` op een vaste plek zetten (bv. `Documenten\Boodschappen`).
   Of met git: `git clone https://github.com/casruger/food-planner.git`.
3. **Setup draaien** (eenmalig, en opnieuw als je de map verplaatst): rechtsklik op de map →
   *Openen in Terminal*, en typ:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
   ```
   Dit zet een snelkoppeling **Boodschappen** op je bureaublad en koppelt `appie://`
   (nodig voor het AH-inloggen) aan deze map, alleen voor jouw Windows-account.
4. **Starten**: dubbelklik *Boodschappen* op het bureaublad. Er opent een zwart venster
   (laat open; sluiten = stoppen) en een pagina in je browser.
5. **Instellingen** op die pagina invullen:
   - *Sheet-URL*: de Apps Script-link die eindigt op `/exec`
     (in de app op je telefoon onder Instellingen; **niet** de link van de spreadsheet zelf).
   - Postcode en huisnummer (voor de AH-bezorgmomenten).
6. **Inloggen**:
   - Picnic: e-mail + wachtwoord op de pagina, daarna de sms-code.
   - AH: knop *Inloggen bij AH*. Na het inloggen vraagt de browser om de Boodschappen-hulp
     te openen: klik *Openen*.

## Waar staat wat

- Code: deze map.
- Je sleutels, instellingen en productkeuzes: `%USERPROFILE%\.foodplanner\`
  (`ah.json`, `picnic.json`, `config.json`, `keuzes.json`). Staan **niet** op GitHub.
  Kopieer `keuzes.json` mee naar een nieuwe computer als je je productkeuzes wilt houden.

## Bestanden

| Bestand | Wat |
|---|---|
| `Boodschappen.cmd` | start de hulp (doel van de snelkoppeling) |
| `server.py` | lokale webserver + vergelijken/klaarzetten |
| `index.html` | de pagina met de knoppen |
| `ah.py`, `picnic.py` | koppelingen met AH en Picnic (onofficiële app-API's) |
| `matching.py` | verpakkingsgrootte lezen, aantallen uitrekenen, voorstel kiezen |
| `appie_handler.py` | vangt de AH-inlogcode op (via `appie://`) |
| `setup.ps1` | eenmalige installatie (snelkoppeling + `appie://`) |
