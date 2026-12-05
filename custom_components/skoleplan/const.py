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
