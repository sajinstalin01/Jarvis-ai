"""Names, palettes, artwork, and panel placement for the desktop themes."""
from dataclasses import dataclass


@dataclass(frozen=True)
class HomeLayout:
    left: tuple[str, ...]
    right: tuple[str, ...]
    reactor_column: int = 1
    below_reactor: tuple[str, ...] = ()
    navigation: str = "left"
    dock_on_top: bool = False


@dataclass(frozen=True)
class HudTheme:
    name: str
    accent: str
    background: str
    surface: str
    layout: HomeLayout
    artwork: str = ""
    artwork_has_holograms: bool = False
    core: str = "text"
    bars: bool = False
    corner: int = 13


THEMES = {
    "advanced": HudTheme(
        "Advanced Holographic HUD", "#00E5FF", "#02060D", "#071B2A",
        HomeLayout(("welcome", "monitor", "actions"), ("clock", "models", "voice", "tasks")),
        "command-horizon.png", True,
    ),
    "neon": HudTheme(
        "Neon Command", "#19DCFF", "#020710", "#051925",
        HomeLayout(("clock", "monitor", "network", "power"), ("models", "shortcuts", "pc_power"),
                   below_reactor=("actions",)),
        "themes/neon-command.webp", True, core="triangle", bars=True, corner=15,
    ),
    "crimson": HudTheme(
        "Crimson Citadel", "#FF5261", "#10060B", "#280F17",
        HomeLayout(("monitor", "clock", "power", "actions"), ("welcome", "models", "voice", "tasks"),
                   reactor_column=0, navigation="right"),
        "themes/crimson-citadel.webp", core="hexagon", bars=True, corner=19,
    ),
    "nexus": HudTheme(
        "Violet Nexus", "#BD9CFF", "#09051A", "#1A1436",
        HomeLayout(("welcome", "models", "voice"), ("clock", "monitor", "tasks", "actions"),
                   reactor_column=2, navigation="top"),
        "themes/violet-nexus.webp", core="lens", corner=9,
    ),
    "classic": HudTheme(
        "Classic JARVIS UI", "#78D5ED", "#080E16", "#102332",
        HomeLayout(("welcome", "clock", "actions"), ("monitor", "models", "tasks", "voice")),
        corner=4,
    ),
    "red": HudTheme(
        "Iron Red HUD", "#FF304F", "#14070C", "#2C1119",
        HomeLayout(("clock", "welcome", "monitor"), ("voice", "models", "tasks"),
                   below_reactor=("actions",), navigation="right"),
        "themes/crimson-citadel.webp", core="hexagon", corner=16,
    ),
    "blue": HudTheme(
        "Cyber Blue HUD", "#009DFF", "#020B19", "#071C37",
        HomeLayout(("monitor", "clock", "network", "tasks"), ("welcome", "models", "voice", "actions"),
                   dock_on_top=True),
        "themes/neon-command.webp", True, core="triangle", bars=True, corner=11,
    ),
    "purple": HudTheme(
        "Purple Neural HUD", "#A855F7", "#10071A", "#211237",
        HomeLayout(("models", "monitor", "welcome"), ("voice", "clock", "actions", "tasks"),
                   reactor_column=2, dock_on_top=True),
        "themes/violet-nexus.webp", core="lens", corner=9,
    ),
    "minimal": HudTheme(
        "Minimal Professional UI", "#80EFFF", "#102030", "#162A3A",
        HomeLayout(("welcome", "monitor", "clock", "actions"), ("models", "voice", "tasks"),
                   navigation="top"),
        bars=True, corner=3,
    ),
    "custom": HudTheme(
        "Custom User Theme", "#00E5FF", "#02060D", "#0D1E2A",
        HomeLayout(("clock", "monitor", "voice"), ("welcome", "models", "tasks", "actions"),
                   navigation="right"),
        corner=10,
    ),
}
