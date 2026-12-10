"""Vendor language files (Language/*.xml) exposed as a simple lookup table."""

from __future__ import annotations

import xml.etree.ElementTree as ElementTree
from dataclasses import dataclass, field

from . import resources

LANGUAGE_DIRECTORY = "Language"


@dataclass(frozen=True)
class KeyFunctionEntry:
    name: str
    type: int
    value: int
    has_submenu: bool

    @property
    def param1(self) -> int:
        return self.value & 0xFF

    @property
    def param2(self) -> int:
        return (self.value >> 8) & 0xFF


@dataclass
class Language:
    file_name: str
    display_name: str
    texts: dict[str, str] = field(default_factory=dict)
    combo_boxes: dict[str, list[tuple[int, str]]] = field(default_factory=dict)
    key_functions: list[KeyFunctionEntry] = field(default_factory=list)
    sub_key_functions: dict[int, list[KeyFunctionEntry]] = field(default_factory=dict)
    debounce_times: list[tuple[int, str]] = field(default_factory=list)

    def text(self, key: str, fallback: str | None = None) -> str:
        return self.texts.get(key, fallback if fallback is not None else key)

    def combo(self, name: str) -> list[tuple[int, str]]:
        return self.combo_boxes.get(name, [])


def available_languages() -> list[str]:
    return [name for name in resources.list_directory(LANGUAGE_DIRECTORY) if name.endswith(".xml")]


LOCALE_DISPLAY_NAMES = {"pt": "Português (Brasil)", "ko": "한국어", "zh": "简体中文"}


def language_for_locale(locale: str | None) -> str:
    """File of the language matching a locale such as pt_BR.UTF-8, falling back to the first one (English)."""
    languages = available_languages()
    wanted = LOCALE_DISPLAY_NAMES.get((locale or "").split("_")[0].split(".")[0].lower())
    return next((name for name in languages if _display_name(name) == wanted), languages[0])


def _display_name(file_name: str) -> str:
    return file_name.removesuffix(".xml").split("-", 1)[-1]


def _parse_combo_boxes(node: ElementTree.Element | None) -> dict[str, list[tuple[int, str]]]:
    boxes: dict[str, list[tuple[int, str]]] = {}
    current: list[tuple[int, str]] = []
    for child in node if node is not None else []:
        if child.tag == "ComboBoxName":
            current = boxes.setdefault((child.text or "").strip(), [])
        elif child.tag == "Item":
            raw = child.get("value", "0")
            value = int(raw, 16) if raw.lower().startswith("0x") else int(raw)
            current.append((value, (child.text or "").strip()))
    return boxes


def _parse_key_functions(node: ElementTree.Element | None) -> list[KeyFunctionEntry]:
    return [
        KeyFunctionEntry(
            name=(child.text or "").strip(),
            type=int(child.get("type", "0"), 16),
            value=int(child.get("value", "0"), 16),
            has_submenu=int(child.get("pull", "0"), 16) > 0,
        )
        for child in (node if node is not None else [])
    ]


def load_language(file_name: str) -> Language:
    root = ElementTree.fromstring(resources.read_text(f"{LANGUAGE_DIRECTORY}/{file_name}"))
    language = Language(file_name=file_name, display_name=_display_name(file_name))
    for section in ("Control", "ToolStripMenuItem", "Setting", "Dialog", "App"):
        node = root.find(section)
        for child in node if node is not None else []:
            language.texts[child.tag] = (child.text or "").strip()
    language.combo_boxes = _parse_combo_boxes(root.find("ComboBox"))
    language.key_functions = _parse_key_functions(root.find("KeyFunction"))
    for entry in _parse_key_functions(root.find("SubKeyFunction")):
        language.sub_key_functions.setdefault(entry.type, []).append(entry)
    debounce = root.find("DebounceTime")
    language.debounce_times = [
        (int(child.get("value", "0"), 16), (child.text or "").strip()) for child in (debounce if debounce is not None else [])
    ]
    return language
