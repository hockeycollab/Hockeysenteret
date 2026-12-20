# Hockeysenteret

Resultater, tabeller, statistikk og nyheter fra NHL, EHL og 1. divisjon for herrer.

Siden oppdateres automatisk rundt kl. 06 og 15.

Kilder: NHL, ESPN, MoneyPuck (ikke-kommersiell bruk), hockey.no, live.hockey.no, NRK, TV 2 og VG.

## Oppdatering

- Dataene hentes automatisk to ganger i døgnet av jobben «Oppdater og publiser» (fanen Actions).
- Full oppdatering når som helst: Actions → «Oppdater og publiser» → **Run workflow**.
- Knappen **Oppfrisk** øverst i appen henter nyeste publiserte versjon og direkte NHL-stillinger fra ESPN.
- Koden som henter data ligger i `src/update.py`, utseendet i `src/template.html`.
