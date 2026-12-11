"""Modern color palette & curated themes for Enforcer Harness v2."""
from __future__ import annotations

from textual.theme import Theme

DEFAULT_THEME_NAME = "obsidian-iris"

OBSIDIAN_IRIS_THEME = Theme(
    name=DEFAULT_THEME_NAME,
    primary="#2f4bff",      # Saturated indigo
    secondary="#38d6ff",    # Crisp sky blue
    accent="#00f0c8",       # Saturated mint
    foreground="#e7eef8",   # High-legibility cool slate
    background="#07090d",   # Darker than the previous obsidian canvas
    surface="#10151d",      # Elevated surface
    panel="#161c28",        # Soft card/panel fill
    success="#34d399",      # Modern emerald
    warning="#f59e0b",      # Warm amber
    error="#fb7185",        # Coral rose
    dark=True,
    variables={
        "block-cursor-text-style": "none",
        "footer-key-foreground": "#00f0c8",
        "input-selection-background": "#2f4bff 35%",
    },
)

CURATED_THEMES: list[tuple[str, str]] = [
    ("obsidian-iris", "Obsidian Iris — Deep slate, soft indigo & mint (Default)"),
    ("tokyo-night", "Tokyo Night — Clean midnight blue & violet"),
    ("catppuccin-mocha", "Catppuccin Mocha — Warm pastel dark"),
    ("rose-pine", "Rosé Pine — Muted pine, iris & gold"),
    ("nord", "Nord — Arctic frost slate"),
    ("dracula", "Dracula — Classic high-contrast dark"),
    ("flexoki", "Flexoki — Warm ink & paper dark"),
    ("gruvbox", "Gruvbox — Warm retro earth"),
    ("catppuccin-latte", "Catppuccin Latte — Crisp modern daylight"),
    ("rose-pine-dawn", "Rosé Pine Dawn — Warm soft daylight"),
]

# Harmonized Rich hex palette for cards, badges, tables, and unified diffs.
PALETTE = {
    "primary": "#2f4bff",
    "accent": "#00f0c8",
    "secondary": "#38d6ff",
    "user": "#4da3ff",
    "planner": "#2f4bff",
    "builder": "#34d399",
    "success": "#34d399",
    "warning": "#f59e0b",
    "error": "#fb7185",
    "muted": "#64748b",
    "subtle": "#334155",
    "surface": "#94a3b8",
    "consultant": "#c084fc",
    "syntax_theme": "monokai",
}
