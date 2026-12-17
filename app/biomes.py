"""Biome names in French, and the descriptive tags the suggestion engine works with."""

BIOME_FR = {
    "ocean": "Océan", "deep_ocean": "Océan profond", "warm_ocean": "Océan chaud",
    "lukewarm_ocean": "Océan tiède", "deep_lukewarm_ocean": "Océan tiède profond",
    "cold_ocean": "Océan froid", "deep_cold_ocean": "Océan froid profond",
    "frozen_ocean": "Océan gelé", "deep_frozen_ocean": "Océan gelé profond",
    "mushroom_fields": "Champs de champignons",
    "jagged_peaks": "Pics déchiquetés", "frozen_peaks": "Pics gelés", "stony_peaks": "Pics rocheux",
    "meadow": "Prairie", "cherry_grove": "Cerisaie", "grove": "Bosquet",
    "snowy_slopes": "Pentes enneigées",
    "windswept_hills": "Collines venteuses", "windswept_gravelly_hills": "Collines graveleuses venteuses",
    "windswept_forest": "Forêt venteuse",
    "forest": "Forêt", "flower_forest": "Forêt fleurie", "taiga": "Taïga",
    "old_growth_pine_taiga": "Taïga de pins primaire", "old_growth_spruce_taiga": "Taïga d'épicéas primaire",
    "snowy_taiga": "Taïga enneigée", "birch_forest": "Forêt de bouleaux",
    "old_growth_birch_forest": "Forêt de bouleaux primaire", "dark_forest": "Forêt noire",
    "pale_garden": "Jardin pâle",
    "jungle": "Jungle", "sparse_jungle": "Jungle clairsemée", "bamboo_jungle": "Jungle de bambous",
    "river": "Rivière", "frozen_river": "Rivière gelée",
    "swamp": "Marais", "mangrove_swamp": "Mangrove",
    "beach": "Plage", "snowy_beach": "Plage enneigée", "stony_shore": "Côte rocheuse",
    "plains": "Plaine", "sunflower_plains": "Plaine de tournesols", "snowy_plains": "Plaine enneigée",
    "ice_spikes": "Pics de glace", "desert": "Désert",
    "savanna": "Savane", "savanna_plateau": "Plateau de savane", "windswept_savanna": "Savane venteuse",
    "badlands": "Badlands", "wooded_badlands": "Badlands boisés", "eroded_badlands": "Badlands érodés",
    "dripstone_caves": "Grottes de spéléothèmes", "lush_caves": "Grottes luxuriantes", "deep_dark": "Abîmes",
}

_OCEAN = {"ocean", "water"}

BIOME_TAGS: dict[str, set[str]] = {
    "plains": {"plains", "temperate", "grassland"},
    "sunflower_plains": {"plains", "temperate", "grassland", "flowers"},
    "meadow": {"meadow", "temperate", "grassland", "flowers", "highland"},
    "forest": {"forest", "temperate", "woods"},
    "flower_forest": {"forest", "temperate", "woods", "flowers"},
    "birch_forest": {"birch", "temperate", "woods"},
    "old_growth_birch_forest": {"birch", "temperate", "woods", "tall_trees"},
    "dark_forest": {"dark_forest", "temperate", "woods", "dense", "tall_trees"},
    "pale_garden": {"pale_garden", "woods", "dense", "eerie"},
    "taiga": {"taiga", "cold", "woods"},
    "old_growth_pine_taiga": {"taiga", "cold", "woods", "tall_trees"},
    "old_growth_spruce_taiga": {"taiga", "cold", "woods", "tall_trees"},
    "snowy_taiga": {"taiga", "snowy", "cold", "woods"},
    "snowy_plains": {"snowy", "cold", "grassland"},
    "ice_spikes": {"ice", "snowy", "cold"},
    "grove": {"snowy", "cold", "woods", "highland", "mountain"},
    "snowy_slopes": {"snowy", "cold", "highland", "mountain"},
    "frozen_peaks": {"peaks", "snowy", "ice", "cold", "mountain", "highland"},
    "jagged_peaks": {"peaks", "snowy", "cold", "mountain", "highland"},
    "stony_peaks": {"peaks", "rocky", "mountain", "highland", "temperate"},
    "windswept_hills": {"windswept", "rocky", "highland", "temperate"},
    "windswept_gravelly_hills": {"windswept", "rocky", "highland", "temperate"},
    "windswept_forest": {"windswept", "woods", "highland", "temperate"},
    "cherry_grove": {"cherry", "temperate", "highland", "flowers", "woods"},
    "desert": {"desert", "hot", "dry", "sandy"},
    "savanna": {"savanna", "hot", "dry", "grassland"},
    "savanna_plateau": {"savanna", "hot", "dry", "grassland", "highland"},
    "windswept_savanna": {"savanna", "hot", "dry", "windswept", "highland"},
    "badlands": {"badlands", "hot", "dry", "rocky"},
    "wooded_badlands": {"badlands", "hot", "dry", "rocky", "highland"},
    "eroded_badlands": {"badlands", "hot", "dry", "rocky", "spires"},
    "jungle": {"jungle", "hot", "wet", "woods", "dense", "tall_trees"},
    "sparse_jungle": {"jungle", "hot", "wet", "woods"},
    "bamboo_jungle": {"jungle", "hot", "wet", "woods", "dense", "bamboo"},
    "swamp": {"swamp", "wet", "temperate", "marsh"},
    "mangrove_swamp": {"mangrove", "swamp", "wet", "hot", "marsh"},
    "mushroom_fields": {"mushroom", "temperate"},
    "river": {"river", "water", "temperate"},
    "frozen_river": {"river", "water", "snowy", "cold"},
    "beach": {"beach", "sandy", "shore", "temperate"},
    "snowy_beach": {"beach", "shore", "snowy", "cold"},
    "stony_shore": {"shore", "rocky", "temperate"},
    "ocean": _OCEAN | {"temperate"},
    "deep_ocean": _OCEAN | {"deep_ocean", "temperate"},
    "warm_ocean": _OCEAN | {"warm_water", "hot"},
    "lukewarm_ocean": _OCEAN | {"warm_water"},
    "deep_lukewarm_ocean": _OCEAN | {"warm_water", "deep_ocean"},
    "cold_ocean": _OCEAN | {"cold"},
    "deep_cold_ocean": _OCEAN | {"cold", "deep_ocean"},
    "frozen_ocean": _OCEAN | {"cold", "snowy", "ice"},
    "deep_frozen_ocean": _OCEAN | {"cold", "snowy", "ice", "deep_ocean"},
    "dripstone_caves": {"cave"},
    "lush_caves": {"cave"},
    "deep_dark": {"cave"},
}


def biome_fr(name: str) -> str:
    return BIOME_FR.get(name, name.replace("_", " ").capitalize())


def biome_tags(name: str) -> set[str]:
    return set(BIOME_TAGS.get(name, set()))


def is_ocean(name: str) -> bool:
    return "ocean" in BIOME_TAGS.get(name, ())


def is_river(name: str) -> bool:
    return "river" in BIOME_TAGS.get(name, ())


def is_water(name: str) -> bool:
    return "water" in BIOME_TAGS.get(name, ())


# Which building style (palette) fits each biome best.
BIOME_THEME = {
    "plains": "medieval", "sunflower_plains": "medieval", "meadow": "alpine",
    "forest": "medieval", "flower_forest": "elven", "birch_forest": "elven",
    "old_growth_birch_forest": "elven", "dark_forest": "gothic", "pale_garden": "pale",
    "taiga": "nordic", "old_growth_pine_taiga": "nordic", "old_growth_spruce_taiga": "nordic",
    "snowy_taiga": "nordic", "snowy_plains": "nordic", "ice_spikes": "ice",
    "grove": "alpine", "snowy_slopes": "alpine", "frozen_peaks": "ice", "jagged_peaks": "alpine",
    "stony_peaks": "mountain", "windswept_hills": "mountain", "windswept_gravelly_hills": "mountain",
    "windswept_forest": "nordic", "cherry_grove": "japanese",
    "desert": "desert", "savanna": "savanna", "savanna_plateau": "savanna", "windswept_savanna": "savanna",
    "badlands": "western", "wooded_badlands": "western", "eroded_badlands": "western",
    "jungle": "tropical", "sparse_jungle": "tropical", "bamboo_jungle": "tropical",
    "swamp": "bayou", "mangrove_swamp": "bayou", "mushroom_fields": "mushroom",
    "river": "medieval", "frozen_river": "nordic",
    "beach": "maritime", "snowy_beach": "nordic", "stony_shore": "maritime",
    "ocean": "atlantis", "deep_ocean": "atlantis", "warm_ocean": "atlantis", "lukewarm_ocean": "atlantis",
    "deep_lukewarm_ocean": "atlantis", "cold_ocean": "atlantis", "deep_cold_ocean": "atlantis",
    "frozen_ocean": "ice", "deep_frozen_ocean": "ice",
    "dripstone_caves": "mountain", "lush_caves": "elven", "deep_dark": "gothic",
}
