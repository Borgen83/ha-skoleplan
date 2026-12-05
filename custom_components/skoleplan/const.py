"""Konstanter for SkolePlan."""

DOMAIN = "skoleplan"

CONF_URL = "url"
CONF_WEEKS = "weeks"
CONF_CATEGORIES = "categories"
CONF_HIDE_GROUPS = "hide_groups"

DEFAULT_NAME = "Skoleplan"
DEFAULT_WEEKS = 3
DEFAULT_CATEGORIES = ["lektion", "begivenhed", "moede", "aarsplan", "ferie"]
UPDATE_HOURS = 2
AARSPLAN_HOURS = 12

# Labels til valgene (dansk). Nøglerne svarer til api.CATEGORIES.
CATEGORY_LABELS = {
    "lektion": "Lektioner (fag, linjefag og valgfag)",
    "begivenhed": "Ture og arrangementer (heldag, udflugter, aktiviteter)",
    "moede": "Møder og fællestimer",
    "maaltid": "Måltider",
    "rengoering": "Rengøring og værelsestjek",
    "stilletid": "Stilletid og lektietid",
    "aften": "Aftenrutiner og nattero",
    "aarsplan": "Årsplan: arrangementer, ture og prøver",
    "ferie": "Årsplan: ferier og helligdage",
}

# Kalendere, der kan vælges ved opsætning
CONF_CALENDARS = "calendars"
CAL_SKEMA = "skema"
CAL_AARSPLAN = "aarsplan"
CALENDAR_LABELS = {
    CAL_SKEMA: "Skema (ugeskema: lektioner, aktiviteter, dagsprogram)",
    CAL_AARSPLAN: "Årsplan (arrangementer, ture, prøver, ferier)",
}
DEFAULT_CALENDARS = [CAL_SKEMA, CAL_AARSPLAN]
AARSPLAN_CATEGORIES = ["aarsplan", "ferie"]
SKEMA_CATEGORIES = ["lektion", "begivenhed", "moede", "maaltid", "rengoering", "stilletid", "aften"]


def enabled_calendars(entry) -> list[str]:
    """Valgte kalendere: indstillinger først, ellers valget ved opsætning."""
    return list(entry.options.get(CONF_CALENDARS, entry.data.get(CONF_CALENDARS, DEFAULT_CALENDARS)))
