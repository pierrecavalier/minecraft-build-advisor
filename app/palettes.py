"""Block palettes: one per building style, each block with a French name and a swatch colour."""

BLOCKS: dict[str, tuple[str, str]] = {
    "cobblestone": ("Pierre taillée", "#7f7f7f"),
    "stone": ("Roche", "#7d7d7d"),
    "stone_bricks": ("Briques de pierre", "#7a7a7a"),
    "mossy_stone_bricks": ("Briques de pierre moussues", "#737960"),
    "mossy_cobblestone": ("Pierre taillée moussue", "#6e775f"),
    "polished_andesite": ("Andésite polie", "#848685"),
    "cobbled_deepslate": ("Ardoise des abîmes taillée", "#4d4d50"),
    "deepslate_bricks": ("Briques d'ardoise des abîmes", "#464646"),
    "deepslate_tiles": ("Carreaux d'ardoise des abîmes", "#36363a"),
    "tuff_bricks": ("Briques de tuf", "#62675f"),
    "polished_blackstone_bricks": ("Briques de pierre noire polie", "#302a32"),
    "calcite": ("Calcite", "#dfe0dc"),
    "oak_planks": ("Planches de chêne", "#a2834f"),
    "oak_log": ("Bûche de chêne", "#6d5533"),
    "spruce_planks": ("Planches d'épicéa", "#735531"),
    "spruce_log": ("Bûche d'épicéa", "#3a2a1a"),
    "stripped_spruce_log": ("Bûche d'épicéa écorcée", "#74593a"),
    "dark_oak_planks": ("Planches de chêne noir", "#422b14"),
    "dark_oak_log": ("Bûche de chêne noir", "#3c2e1a"),
    "stripped_dark_oak_log": ("Bûche de chêne noir écorcée", "#483824"),
    "birch_planks": ("Planches de bouleau", "#c0af79"),
    "birch_log": ("Bûche de bouleau", "#d8d7d2"),
    "jungle_planks": ("Planches d'acajou", "#a0734d"),
    "jungle_log": ("Bûche d'acajou", "#554a1c"),
    "acacia_planks": ("Planches d'acacia", "#a85a32"),
    "acacia_log": ("Bûche d'acacia", "#676157"),
    "mangrove_planks": ("Planches de palétuvier", "#763631"),
    "mangrove_log": ("Bûche de palétuvier", "#544429"),
    "cherry_planks": ("Planches de cerisier", "#e3b3ad"),
    "cherry_leaves": ("Feuilles de cerisier", "#e9a6c8"),
    "pale_oak_planks": ("Planches de chêne pâle", "#e4d9d6"),
    "pale_oak_log": ("Bûche de chêne pâle", "#5b5452"),
    "pale_moss_block": ("Bloc de mousse pâle", "#848b80"),
    "resin_bricks": ("Briques de résine", "#d0611d"),
    "bamboo_planks": ("Planches de bambou", "#c4af52"),
    "sandstone": ("Grès", "#d8cb9b"),
    "smooth_sandstone": ("Grès lisse", "#e0d6aa"),
    "cut_sandstone": ("Grès taillé", "#d9cd9e"),
    "cut_red_sandstone": ("Grès rouge taillé", "#bd6a2c"),
    "terracotta": ("Terre cuite", "#985e43"),
    "white_terracotta": ("Terre cuite blanche", "#d1b2a1"),
    "orange_terracotta": ("Terre cuite orange", "#a05325"),
    "red_terracotta": ("Terre cuite rouge", "#8f3d2e"),
    "blue_terracotta": ("Terre cuite bleue", "#4a3b5b"),
    "mud_bricks": ("Briques de boue", "#8a6a4f"),
    "packed_mud": ("Boue compacte", "#8e6b50"),
    "hay_block": ("Botte de foin", "#b5970c"),
    "white_concrete": ("Béton blanc", "#cfd5d6"),
    "white_wool": ("Laine blanche", "#e9ecec"),
    "glass": ("Verre", "#c0dce4"),
    "prismarine": ("Prismarine", "#63a397"),
    "prismarine_bricks": ("Briques de prismarine", "#63ab9e"),
    "dark_prismarine": ("Prismarine sombre", "#345c4c"),
    "sea_lantern": ("Lanterne aquatique", "#acc8be"),
    "tube_coral_block": ("Bloc de corail tubulaire", "#3157d1"),
    "weathered_cut_copper": ("Cuivre taillé patiné", "#64a77e"),
    "packed_ice": ("Glace compacte", "#8eb4fa"),
    "blue_ice": ("Glace bleue", "#74a8fd"),
    "ice": ("Glace", "#91b7fd"),
    "snow_block": ("Bloc de neige", "#f5fbfb"),
    "mushroom_stem": ("Pied de champignon", "#cbc4b9"),
    "red_mushroom_block": ("Bloc de champignon rouge", "#c82e2d"),
    "brown_mushroom_block": ("Bloc de champignon brun", "#956f51"),
    "mycelium": ("Mycélium", "#6f6265"),
    "shroomlight": ("Champilampe", "#f19646"),
    "lantern": ("Lanterne", "#f6c26a"),
    "soul_lantern": ("Lanterne des âmes", "#67c9d1"),
    "moss_block": ("Bloc de mousse", "#596e2d"),
    "oak_leaves": ("Feuilles de chêne", "#4c8a2a"),
    "spruce_leaves": ("Feuilles d'épicéa", "#3a5e3a"),
    "jungle_leaves": ("Feuilles d'acajou", "#3b8a1a"),
    "flowering_azalea_leaves": ("Feuilles d'azalée fleurie", "#6a7f3a"),
    "barrel": ("Tonneau", "#8a6a3b"),
    "dead_bush": ("Buisson mort", "#6b5030"),
}

ROLES = {
    "base": "Fondations",
    "walls": "Murs",
    "frame": "Poutres / encadrements",
    "roof": "Toit",
    "accent": "Accents",
    "light": "Éclairage",
    "deco": "Décoration",
}

THEMES: dict[str, dict] = {
    "medieval": {"label": "médiéval", "base": "cobblestone", "walls": "oak_planks", "frame": "spruce_log",
                 "roof": "dark_oak_planks", "accent": "stone_bricks", "light": "lantern", "deco": "oak_leaves"},
    "nordic": {"label": "nordique", "base": "cobblestone", "walls": "spruce_planks", "frame": "stripped_spruce_log",
               "roof": "deepslate_tiles", "accent": "stone_bricks", "light": "lantern", "deco": "spruce_leaves"},
    "alpine": {"label": "alpin", "base": "stone_bricks", "walls": "spruce_planks", "frame": "dark_oak_log",
               "roof": "dark_oak_planks", "accent": "white_terracotta", "light": "lantern", "deco": "snow_block"},
    "mountain": {"label": "montagnard", "base": "cobbled_deepslate", "walls": "stone_bricks", "frame": "spruce_log",
                 "roof": "deepslate_tiles", "accent": "tuff_bricks", "light": "lantern", "deco": "moss_block"},
    "desert": {"label": "désertique", "base": "sandstone", "walls": "smooth_sandstone", "frame": "cut_sandstone",
               "roof": "smooth_sandstone", "accent": "blue_terracotta", "light": "lantern", "deco": "acacia_planks"},
    "western": {"label": "western", "base": "terracotta", "walls": "spruce_planks", "frame": "dark_oak_log",
                "roof": "dark_oak_planks", "accent": "orange_terracotta", "light": "lantern", "deco": "dead_bush"},
    "savanna": {"label": "safari", "base": "mud_bricks", "walls": "packed_mud", "frame": "acacia_log",
                "roof": "hay_block", "accent": "acacia_planks", "light": "lantern", "deco": "terracotta"},
    "tropical": {"label": "tropical", "base": "mossy_cobblestone", "walls": "jungle_planks", "frame": "jungle_log",
                 "roof": "bamboo_planks", "accent": "mossy_stone_bricks", "light": "lantern", "deco": "jungle_leaves"},
    "bayou": {"label": "bayou", "base": "mud_bricks", "walls": "mangrove_planks", "frame": "mangrove_log",
              "roof": "dark_oak_planks", "accent": "mossy_cobblestone", "light": "lantern", "deco": "moss_block"},
    "japanese": {"label": "japonais", "base": "polished_andesite", "walls": "white_concrete",
                 "frame": "stripped_dark_oak_log", "roof": "deepslate_tiles", "accent": "cherry_planks",
                 "light": "lantern", "deco": "cherry_leaves"},
    "elven": {"label": "elfique", "base": "mossy_stone_bricks", "walls": "birch_planks", "frame": "birch_log",
              "roof": "weathered_cut_copper", "accent": "calcite", "light": "lantern",
              "deco": "flowering_azalea_leaves"},
    "gothic": {"label": "gothique", "base": "deepslate_bricks", "walls": "dark_oak_planks", "frame": "dark_oak_log",
               "roof": "deepslate_tiles", "accent": "polished_blackstone_bricks", "light": "soul_lantern",
               "deco": "mossy_cobblestone"},
    "pale": {"label": "spectral", "base": "cobbled_deepslate", "walls": "pale_oak_planks", "frame": "pale_oak_log",
             "roof": "deepslate_tiles", "accent": "resin_bricks", "light": "soul_lantern", "deco": "pale_moss_block"},
    "maritime": {"label": "maritime", "base": "stone_bricks", "walls": "white_terracotta", "frame": "spruce_log",
                 "roof": "dark_prismarine", "accent": "red_terracotta", "light": "sea_lantern", "deco": "barrel"},
    "pirate": {"label": "pirate", "base": "mossy_cobblestone", "walls": "dark_oak_planks", "frame": "spruce_log",
               "roof": "spruce_planks", "accent": "white_wool", "light": "lantern", "deco": "barrel"},
    "atlantis": {"label": "atlante", "base": "prismarine_bricks", "walls": "glass", "frame": "dark_prismarine",
                 "roof": "glass", "accent": "prismarine", "light": "sea_lantern", "deco": "tube_coral_block"},
    "ice": {"label": "glaciaire", "base": "packed_ice", "walls": "snow_block", "frame": "blue_ice",
            "roof": "ice", "accent": "spruce_planks", "light": "sea_lantern", "deco": "snow_block"},
    "mushroom": {"label": "féerique", "base": "mycelium", "walls": "mushroom_stem", "frame": "brown_mushroom_block",
                 "roof": "red_mushroom_block", "accent": "mushroom_stem", "light": "shroomlight",
                 "deco": "brown_mushroom_block"},
}


def palette(theme_id: str) -> list[dict]:
    theme = THEMES[theme_id]
    out = []
    for role, role_label in ROLES.items():
        block = theme[role]
        name, color = BLOCKS[block]
        out.append({"role": role, "role_label": role_label, "id": f"minecraft:{block}", "name": name, "color": color})
    return out


LIGHT_PLURAL = {
    "lantern": "lanternes", "soul_lantern": "lanternes des âmes",
    "sea_lantern": "lanternes aquatiques", "shroomlight": "champilampes",
}


def block_names(theme_id: str) -> dict[str, str]:
    """role -> French block name, used to fill the {walls}, {roof}... placeholders of the build steps.

    {light} is always used after "des"/"de" in the steps, so it is given in the plural.
    """
    theme = THEMES[theme_id]
    names = {role: BLOCKS[theme[role]][0].lower() for role in ROLES}
    names["light"] = LIGHT_PLURAL.get(theme["light"], names["light"])
    return names


# Rough colour of a block from the words of its id, for blocks outside BLOCKS (swatches, and the
# 3D view when the game's textures are missing).
COLOR_WORDS = [
    ("white", "#e9ecec"), ("light_gray", "#9d9d97"), ("gray", "#474f52"), ("black", "#1d1d21"),
    ("brown", "#835432"), ("red", "#a12722"), ("orange", "#f07613"), ("yellow", "#f8c527"),
    ("lime", "#70b919"), ("green", "#546d1b"), ("cyan", "#158991"), ("light_blue", "#3aafd9"),
    ("blue", "#35399d"), ("purple", "#792aac"), ("magenta", "#bd44b3"), ("pink", "#ed8dac"),
    ("oxidized", "#4fab90"), ("weathered", "#6c9f6e"), ("exposed", "#a1775e"), ("copper", "#c06a4a"),
    ("gold", "#f6d03d"), ("iron", "#d8d8d8"), ("diamond", "#62e3dc"), ("emerald", "#2ad063"),
    ("lapis", "#1f43a2"), ("redstone", "#aa1c0b"), ("amethyst", "#8a61c3"), ("quartz", "#ece6df"),
    ("purpur", "#a97ea9"), ("prismarine", "#5fa294"), ("end_stone", "#dbdea1"), ("obsidian", "#1b1426"),
    ("blackstone", "#2b2328"), ("deepslate", "#4d4d50"), ("tuff", "#6c6d66"), ("calcite", "#dfe0dc"),
    ("nether", "#2c1519"), ("crimson", "#6a344b"), ("warped", "#2b6963"), ("mud", "#8a6a4e"),
    ("sandstone", "#d8cb9b"), ("sand", "#dbd3a0"), ("terracotta", "#985e43"), ("brick", "#966253"),
    ("granite", "#9a6a59"), ("diorite", "#bdbcbd"), ("andesite", "#888889"), ("cobble", "#7f7f7f"),
    ("stone", "#7d7d7d"), ("dark_oak", "#432b14"), ("spruce", "#725436"), ("birch", "#c0af79"),
    ("jungle", "#a07350"), ("acacia", "#a85a32"), ("mangrove", "#763631"), ("cherry", "#e2b3ad"),
    ("pale_oak", "#e5dad8"), ("bamboo", "#c4b04f"), ("oak", "#a2824e"), ("glass", "#c0dce4"),
    ("ice", "#91b7fd"), ("snow", "#f5fbfb"), ("leaves", "#4c8a2a"), ("moss", "#596e2d"),
    ("glow", "#f6c26a"), ("lantern", "#f6c26a"), ("torch", "#f6c26a"), ("hay", "#b5970c"),
]


def block_info(block: str) -> tuple[str, str]:
    """(name, colour) of any block: the French name when known, else a readable id."""
    if block in BLOCKS:
        return BLOCKS[block]
    color = next((c for w, c in COLOR_WORDS if w in block), "#9a9a9a")
    return block.replace("_", " ").capitalize(), color
