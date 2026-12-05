# SkolePlan (SkoleIT) til Home Assistant

Henter en elevs skema fra **SkolePlan** (SkoleIT), som bruges af mange efterskoler og friskoler, og viser det som en kalender i Home Assistant.

*English: Home Assistant integration that exposes a student's SkolePlan (SkoleIT) schedule as a calendar entity.*

## Hvad den gør

- Logger ind med brugernavn og adgangskode (samme som på skolens SkolePlan-side).
- Henter skemaet for denne uge og et valgfrit antal uger frem (standard 3). Opdaterer hver anden time.
- Henter skoleårets **årsplan** (begge halvår) to gange i døgnet: ture, arrangementer, prøver, ferier og helligdage.
- Laver op til to kalendere, som du vælger ved opsætningen:
  - **Skema**, fx `calendar.elevens_skoleplan`: ugeskemaet med lektioner, aktiviteter og dagsprogram.
  - **Årsplan**, fx `calendar.elevens_skoleplan_arsplan`: arrangementer, ture, prøver, ferier og helligdage.
- Du vælger, hvad der vises (se *Valg* nedenfor), helt ned til enkelte fag.
- Husker hentede uger, så kalenderen stadig virker, hvis SkolePlan er nede.
- Beder om adgangskoden igen i HA, hvis login bliver afvist.

## Installation

### Via Marketplace (HA 2026.11+) eller HACS

1. Åbn **Indstillinger → Marketplace** (eller HACS).
2. Vælg **Tilføj fra link** / *Custom repositories* og indsæt `https://github.com/Borgen83/ha-skoleplan` (type: Integration).
3. Installér **SkolePlan (SkoleIT)** og genstart Home Assistant.

### Manuelt

Kopiér mappen `custom_components/skoleplan` til `/config/custom_components/` og genstart Home Assistant.

## Opsætning

**Indstillinger → Enheder og tjenester → Tilføj integration → SkolePlan (SkoleIT)**

| Felt | Eksempel |
|---|---|
| Navn på kalenderen | `Elevens skoleplan` |
| Skolens SkolePlan-adresse | `https://minskole.skoleplan.skoleit.dk` |
| Brugernavn / adgangskode | Som på SkolePlan-hjemmesiden |
| Kalendere der oprettes | Skema, Årsplan eller begge |

## Valg

Under **Konfigurer** på integrationen:

**1. Kalendere og kategorier.** Her kan du slå skema- og årsplan-kalenderen til og fra. En fravalgt kalender fjernes fra Home Assistant. Integrationen sorterer hver post i skemaet ud fra SkolePlans type og titlen:

Kategorierne "Årsplan: …" bestemmer, hvad årsplan-kalenderen viser. Resten bestemmer, hvad skema-kalenderen viser.

| Kategori | Eksempler | Standard |
|---|---|---|
| Lektioner | Dansk, Matematik, Håndbold, VFP, Musikteater | til |
| Ture og arrangementer | Studietur, Skitur | til |
| Møder og fællestimer | Basismøde, Fællestime | til |
| Måltider | Morgenmad, Frokost, Aftensmad, Mokost | fra |
| Rengøring og værelsestjek | Værelsesrengøring, Områderengøring | fra |
| Stilletid og lektietid | Stilletid | fra |
| Aftenrutiner og nattero | På eget værelse, Lyset er slukket | fra |
| Årsplan: arrangementer, ture og prøver | Forældredag, Elevfest, Skitur, Mundtlige prøver | til |
| Årsplan: ferier og helligdage | Efterårsferie, Juleferie, 2. påskedag | til |

Antal uger der hentes vælges også her (1–8, standard 3).

**2. Fag.** Er Lektioner valgt, kommer et trin mere med alle fag og hold, integrationen har set i skemaet. Fravælg dem, der ikke skal vises. Nye fag vises automatisk.

### Årsplanen

Årsplanen er et gitter med måneder og dage, ikke et skema, så den læses anderledes:

- Samme titel på flere dage i træk bliver én begivenhed over flere dage (fx *Efterårsferie* 12.–15. oktober).
- Står der et tidsrum i titlen (*Forældredag kl.17-20*), bliver begivenheden lagt på det tidspunkt.
- Linjer under en titel, der er en detalje (*kl.19-21*, *Afrejse ca. kl 14.*, *Hjemkomst …*), kommer med i beskrivelsen. Andre linjer bliver egne begivenheder.
- Ture, der både står i årsplanen og som heldagspost i skemaet, vises kun i årsplan-kalenderen, når den er slået til.

Hver begivenhed får kategorien som beskrivelse, og kalenderens tilstand har attributten `kategori` for den næste begivenhed.

## Begrænsninger

- Kun login med brugernavn og adgangskode. Login med MitID eller UNI-login understøttes ikke.
- Integrationen læser skemasiden (`FSkema.aspx`) og er ikke et officielt API. Ændrer SkoleIT siden, kan integrationen holde op med at virke.
- Har en forælder flere børn på samme skole, hentes skemaet for det barn, SkolePlan viser som standard.

## Data og privatliv

Adgangskoden gemmes i Home Assistants egen konfiguration og sendes kun til skolens SkolePlan-adresse. Integrationen sender ingen data andre steder hen.

## Udvikling

```
python3 tests/test_api.py
```

Testen kører login, ugeskift og parsing mod en efterligning af SkolePlan-siden.

## Licens

MIT. Projektet er ikke tilknyttet SkoleIT. Ikonet er tegnet til dette projekt og er ikke SkoleIT's logo.
