"""The reefs, what lives on them, and how NOAA's heat readings turn into what the
scene shows.

Each reef is one of NOAA Coral Reef Watch's Regional Virtual Stations: a reef
region whose satellite sea temperature they track every day, with the heat stress
that has built up over the last 12 weeks (Degree Heating Weeks, DHW) and their
Bleaching Alert Area level (BAA).
"""

# id (NOAA's station), name, the line under it, region, look, visitors
REEFS = (
    ("gbr_northern", "Great Barrier Reef", "North, Australia", "australia", "indo", ("green_turtle", "manta", "blacktip", "dugong")),
    ("gbr_central", "Great Barrier Reef", "Central, Australia", "australia", "indo", ("green_turtle", "manta", "blacktip")),
    ("gbr_southern", "Great Barrier Reef", "South, Australia", "australia", "indo", ("green_turtle", "manta", "eagle_ray")),
    ("ningaloo", "Ningaloo Reef", "Western Australia", "australia", "indo", ("whale_shark", "manta", "green_turtle", "dugong")),
    ("west_papua", "Raja Ampat", "West Papua, Indonesia", "asia", "indo", ("manta", "blacktip", "hawksbill")),
    ("east_java_bali", "Bali", "Indonesia", "asia", "indo", ("mola", "manta", "green_turtle")),
    ("central_philippines", "Visayas", "Philippines", "asia", "indo", ("whale_shark", "green_turtle", "blacktip")),
    ("southern_ryukyu_islands", "Okinawa", "Yaeyama Islands, Japan", "asia", "indo", ("manta", "green_turtle", "hawksbill")),
    ("palau", "Palau", "Micronesia", "pacific", "indo", ("grey_reef_shark", "jellyfish", "manta")),
    ("fiji", "Fiji", "South Pacific", "pacific", "soft", ("blacktip", "grey_reef_shark", "green_turtle")),
    ("society_archipelago", "Tahiti & Moorea", "French Polynesia", "pacific", "indo", ("blacktip", "eagle_ray", "green_turtle", "dolphin")),
    ("hawaii", "Hawaii", "Main islands, USA", "pacific", "hawaii", ("green_turtle", "monk_seal", "manta", "dolphin")),
    ("galapagos", "Galapagos", "Ecuador", "pacific", "galapagos", ("hammerhead", "sea_lion", "marine_iguana", "green_turtle")),
    ("maldives", "Maldives", "Indian Ocean", "indian", "indo", ("manta", "whale_shark", "blacktip")),
    ("seychelles", "Seychelles", "Indian Ocean", "indian", "indo", ("hawksbill", "whale_shark", "eagle_ray")),
    ("chagos_archipelago", "Chagos", "Indian Ocean", "indian", "indo", ("grey_reef_shark", "manta", "hawksbill")),
    ("kenya", "Kenya", "East Africa", "indian", "indo", ("green_turtle", "dolphin", "whale_shark")),
    ("egypt", "Red Sea", "Egypt", "redsea", "redsea", ("dolphin", "dugong", "green_turtle")),
    ("gulf_of_aqaba", "Gulf of Aqaba", "Eilat & Aqaba", "redsea", "redsea", ("green_turtle", "dolphin")),
    ("sudan", "Sudanese Red Sea", "Sudan", "redsea", "redsea", ("hammerhead", "grey_reef_shark", "manta")),
    ("eastern_persian_gulf", "Persian Gulf", "UAE & Iran", "redsea", "gulf", ("dugong", "hawksbill")),
    ("florida_keys", "Florida Keys", "USA", "atlantic", "caribbean", ("manatee", "nurse_shark", "eagle_ray", "hawksbill")),
    ("belize", "Belize", "Mesoamerican Reef", "atlantic", "caribbean", ("manatee", "whale_shark", "nurse_shark", "eagle_ray")),
    ("quintana_roo", "Cozumel", "Quintana Roo, Mexico", "atlantic", "caribbean", ("eagle_ray", "hawksbill", "nurse_shark")),
    ("honduras", "Roatan", "Bay Islands, Honduras", "atlantic", "caribbean", ("whale_shark", "eagle_ray", "hawksbill")),
    ("cayman_islands", "Cayman Islands", "Caribbean", "atlantic", "caribbean", ("eagle_ray", "hawksbill", "nurse_shark")),
    ("central_bahamas", "Bahamas", "Central islands", "atlantic", "caribbean", ("grey_reef_shark", "eagle_ray", "dolphin")),
    ("abc_islands", "Bonaire & Curacao", "Dutch Caribbean", "atlantic", "caribbean", ("hawksbill", "eagle_ray")),
    ("bermuda", "Bermuda", "North Atlantic", "atlantic", "caribbean", ("green_turtle", "eagle_ray")),
)
IDS = tuple(r[0] for r in REEFS)
BY_ID = {r[0]: r for r in REEFS}

REGIONS = (
    ("all", "The whole world"),
    ("australia", "Australia"),
    ("asia", "Coral Triangle & Asia"),
    ("pacific", "Pacific islands"),
    ("indian", "Indian Ocean"),
    ("redsea", "Red Sea & Gulf"),
    ("atlantic", "Caribbean & Atlantic"),
)

# what each kind of reef is made of and who lives there. corals are named in
# tools/corals.py; weights say how often each is picked. fish: (species, weight,
# need) where need is how much it depends on living coral: 1 vanishes as the coral
# dies, 0 doesn't mind, -1 does better on a reef gone to weed. schools: (species,
# how many). water: top and deep colour, then the sand
LOOKS = {
    "indo": {
        "back": (("staghorn_brown", 3), ("staghorn_purple", 2), ("staghorn_green", 2), ("table_green", 2), ("table_brown", 2),
                 ("brain_green", 2), ("brain_tan", 1), ("boulder_purple", 2), ("boulder_brown", 2), ("boulder_blue", 1),
                 ("plates_green", 2), ("cauliflower_pink", 2), ("fingers_purple", 1)),
        "front": (("staghorn_brown", 2), ("table_green", 2), ("boulder_purple", 1), ("brain_green", 1), ("plates_green", 1),
                  ("cauliflower_pink", 1)),
        "sway": (("soft_pink", 2), ("soft_purple", 2), ("soft_orange", 1), ("fan_red", 2), ("leather", 1)),
        "anemone": ("anemone_green", "anemone_pink"),
        "floor": (("clam_blue", 2), ("clam_green", 1), ("starfish_blue", 2), ("urchin", 1)),
        "fish": (("regal_tang", 3, 0), ("moorish_idol", 2, 0.5), ("butterflyfish", 3, 1), ("parrotfish", 2, -1),
                 ("emperor_angel", 2, 0.5), ("coral_trout", 1, 0.5), ("humphead_wrasse", 1, 0.5), ("damselfish", 1, -1),
                 ("lionfish", 1, 0.3)),
        "schools": (("anthias", 12), ("chromis", 12), ("silverside", 16)),
        "water": ((40, 175, 205), (8, 62, 120), (226, 208, 160)),
    },
    "soft": {
        # fiji, the soft coral capital
        "back": (("staghorn_purple", 2), ("table_brown", 2), ("boulder_blue", 2), ("brain_tan", 1), ("plates_green", 2),
                 ("cauliflower_pink", 2), ("boulder_purple", 1)),
        "front": (("table_brown", 1), ("boulder_blue", 1), ("staghorn_purple", 1), ("plates_green", 1)),
        "sway": (("soft_pink", 3), ("soft_purple", 3), ("soft_orange", 3), ("fan_red", 2), ("leather", 2)),
        "anemone": ("anemone_pink",),
        "floor": (("clam_blue", 1), ("starfish_blue", 2), ("urchin", 1)),
        "fish": (("anthias", 2, 0.5), ("regal_tang", 2, 0), ("moorish_idol", 2, 0.5), ("butterflyfish", 3, 1),
                 ("parrotfish", 2, -1), ("emperor_angel", 2, 0.5), ("lionfish", 1, 0.3), ("damselfish", 1, -1)),
        "schools": (("anthias", 16), ("chromis", 12)),
        "water": ((35, 165, 210), (6, 55, 118), (230, 215, 175)),
    },
    "redsea": {
        "back": (("staghorn_brown", 2), ("table_brown", 2), ("table_green", 1), ("brain_tan", 2), ("boulder_brown", 2),
                 ("boulder_purple", 1), ("plates_brown", 2), ("fingers_tan", 1), ("cauliflower_brown", 2)),
        "front": (("table_brown", 2), ("boulder_brown", 1), ("staghorn_brown", 1), ("brain_tan", 1), ("plates_brown", 1)),
        "sway": (("soft_orange", 2), ("soft_pink", 2), ("soft_purple", 1), ("fan_red", 2), ("leather", 1)),
        "anemone": ("anemone_green",),
        "floor": (("clam_blue", 2), ("starfish_blue", 1), ("urchin", 1)),
        "fish": (("bannerfish", 3, 0.5), ("butterflyfish", 2, 1), ("lionfish", 2, 0.3), ("parrotfish", 2, -1),
                 ("humphead_wrasse", 1, 0.5), ("emperor_angel", 1, 0.5), ("regal_tang", 1, 0), ("damselfish", 1, -1)),
        "schools": (("anthias", 18), ("silverside", 16)),
        "water": ((30, 150, 220), (6, 45, 118), (238, 225, 190)),
    },
    "gulf": {
        # the hottest reefs on earth: hardy boulders and brain corals, fewer kinds
        "back": (("boulder_brown", 3), ("brain_tan", 3), ("boulder_blue", 1), ("plates_brown", 2), ("cauliflower_brown", 1),
                 ("fingers_tan", 1)),
        "front": (("boulder_brown", 2), ("brain_tan", 2), ("plates_brown", 1)),
        "sway": (("seagrass", 3), ("soft_orange", 1)),
        "anemone": (),
        "floor": (("starfish_blue", 1), ("urchin", 2), ("clam_green", 1)),
        "fish": (("butterflyfish", 2, 1), ("damselfish", 3, -1), ("yellowtail_snapper", 2, 0), ("parrotfish", 1, -1),
                 ("coral_trout", 1, 0.5)),
        "schools": (("silverside", 18),),
        "water": ((70, 185, 180), (14, 82, 106), (232, 215, 170)),
    },
    "hawaii": {
        # cauliflower, finger and lobe corals on old lava
        "back": (("cauliflower_pink", 2), ("cauliflower_brown", 3), ("fingers_tan", 3), ("boulder_brown", 2),
                 ("boulder_blue", 1), ("rock_dark", 2)),
        "front": (("cauliflower_brown", 2), ("fingers_tan", 2), ("boulder_brown", 1), ("rock_dark", 1)),
        "sway": (("seagrass", 2), ("leather", 1)),
        "anemone": (),
        "floor": (("urchin", 3), ("starfish_red", 1)),
        "fish": (("yellow_tang", 4, 0), ("moorish_idol", 2, 0.5), ("humuhumu", 2, 0.3), ("butterflyfish", 2, 1),
                 ("parrotfish", 2, -1), ("damselfish", 1, -1)),
        "schools": (("yellow_tang", 6), ("chromis", 12)),
        "water": ((40, 160, 215), (6, 50, 125), (225, 215, 190)),
    },
    "galapagos": {
        # cold-water rocky reefs, a few hardy corals, sea lions and iguanas
        "back": (("rock_grey", 3), ("rock_dark", 3), ("boulder_brown", 2), ("cauliflower_brown", 2)),
        "front": (("rock_dark", 2), ("rock_grey", 1), ("boulder_brown", 1)),
        "sway": (("seagrass", 2), ("seaweed", 1), ("fan_purple", 1)),
        "anemone": (),
        "floor": (("urchin", 4), ("starfish_red", 2)),
        "fish": (("king_angel", 3, 0.3), ("yellowtail_surgeon", 3, -1), ("damselfish", 2, -1), ("parrotfish", 1, -1),
                 ("barracuda", 1, 0)),
        "schools": (("yellowtail_surgeon", 14), ("silverside", 20)),
        "water": ((60, 165, 170), (12, 68, 92), (150, 140, 122)),
    },
    "caribbean": {
        "back": (("elkhorn", 2), ("staghorn_brown", 2), ("brain_green", 2), ("brain_tan", 2), ("star_green", 2),
                 ("boulder_brown", 1), ("pillar", 1), ("plates_brown", 1), ("fingers_tan", 1), ("tube_purple", 2),
                 ("tube_yellow", 1), ("barrel", 1)),
        "front": (("elkhorn", 2), ("brain_green", 1), ("star_green", 1), ("barrel", 1), ("tube_purple", 1), ("pillar", 1)),
        "sway": (("fan_purple", 3), ("rod_purple", 2), ("rod_brown", 2), ("seagrass", 1)),
        "anemone": (),
        "floor": (("starfish_red", 1), ("urchin", 2)),
        "fish": (("blue_tang", 3, 0), ("queen_angel", 2, 0.5), ("french_angel", 1, 0.5), ("stoplight_parrot", 3, -1),
                 ("yellowtail_snapper", 2, 0), ("french_grunt", 2, 0.3), ("sergeant_major", 2, -1), ("barracuda", 1, 0),
                 ("lionfish", 1, 0)),
        "schools": (("french_grunt", 10), ("sergeant_major", 10), ("silverside", 18)),
        "water": ((50, 195, 210), (8, 80, 135), (240, 228, 196)),
    },
}

# NOAA's Bleaching Alert Area levels, 0 to 7, and colours for them that show on LEDs
ALERTS = ("No stress", "Watch", "Warning", "Alert 1", "Alert 2", "Alert 3", "Alert 4", "Alert 5")
ALERT_COLOURS = ((110, 215, 255), (255, 235, 0), (255, 165, 0), (255, 50, 30), (210, 0, 40), (230, 0, 140),
                 (165, 30, 215), (110, 70, 255))

# what the last 12 weeks of heat (DHW, in °C-weeks) mean for the coral, as NOAA's
# guidance has it: bleaching likely from 4, severe bleaching and some deaths from 8,
# many corals dying from 12, most from 16 to 20
CONDITIONS = ((1, "Healthy"), (4, "Heat stressed"), (8, "Bleaching"), (12, "Severe bleaching"), (16, "Corals dying"),
              (1000, "Mass die-off"))

# filters for the tour
KINDS = (
    ("any", "Every reef"),
    ("healthy", "Healthy now"),
    ("stressed", "Under heat stress"),
    ("bleaching", "Bleaching now"),
)


def severity(dhw, baa):
    # the alert level whose colour fits what the coral is going through: NOAA's own,
    # or higher while the bleaching from heat that has since eased is still there
    from_heat = 0
    for level, least in ((7, 20), (6, 16), (5, 12), (4, 8), (3, 4)):
        if dhw >= least:
            from_heat = level
            break
    return min(7, max(baa, from_heat))


def alert_words(dhw, baa):
    # NOAA's alert level, or "Heat easing" when the heat has dropped but the
    # bleaching it caused is still there
    if baa <= 1 and dhw >= 4:
        return "Heat easing"
    return ALERTS[min(baa, 7)]


def condition(dhw):
    for top, name in CONDITIONS:
        if dhw < top:
            return name
    return CONDITIONS[-1][1]


def kind_of(dhw, baa):
    # healthy, stressed or bleaching
    if dhw >= 4 or baa >= 3:
        return "bleaching"
    if dhw >= 1 or baa >= 2:
        return "stressed"
    return "healthy"


def matches(kind, dhw, baa):
    if kind == "any":
        return True
    k = kind_of(dhw, baa)
    if kind == "stressed":
        return k != "healthy"
    return k == kind


def health(dhw, baa):
    # how pale (0 to 1) and how dead (0 to 1) the reef as a whole looks
    pale = min(1.0, max(0.0, (dhw - 0.5) / 6.5))
    if baa >= 1:
        pale = max(pale, 0.06 * baa)
    dead = min(1.0, max(0.0, (dhw - 7) / 11))
    return pale, dead


# a demo of every alert level, each on a different reef so the looks change too.
# (reef, dhw, baa)
DEMO = (
    ("gbr_northern", 0.0, 0),
    ("hawaii", 0.3, 1),
    ("east_java_bali", 2.4, 2),
    ("west_papua", 5.0, 3),
    ("florida_keys", 9.5, 4),
    ("egypt", 13.0, 5),
    ("belize", 16.5, 6),
    ("galapagos", 21.0, 7),
)
