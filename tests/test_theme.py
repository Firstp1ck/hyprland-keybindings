"""The standalone theme must not reach Omarchy, whose shell provides its own qs.Commons."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
# What the shared files may read from Omarchy's shell in both modes.
SHARED = {"Color.foreground", "Color.background", "Color.accent", "Color.urgent", "Color.popups.border",
          "Color.menu.scrim", "Style.space", "Style.cornerRadius", "Style.font.family", "Style.font.body",
          "Style.font.bodySmall", "Style.font.caption", "Style.normalFillFor", "Style.hoverFillFor",
          "Style.selectedFillFor"}


class ThemeTests(unittest.TestCase):
    def test_standalone_tokens_are_only_read_in_standalone_mode(self):
        for name in ("Keybindings.qml", "MapTransfer.qml"):
            for number, line in enumerate((ROOT / name).read_text().splitlines(), 1):
                for match in re.finditer(r"Commons\.((?:Color|Style)(?:\.[a-z]\w*)+)", line):
                    token = re.sub(r"\.[rgb]$", "", match[1])
                    if token not in SHARED:
                        self.assertRegex(line[:match.start()], r"(?:: |return )(?:root\.|transfer\.host\.)?standalone \? $", f"{name}:{number} reads {token} on Omarchy")

    def test_shared_files_own_no_colors(self):
        for name in ("Keybindings.qml", "MapTransfer.qml", "Ui/Button.qml", "Ui/TextField.qml", "Ui/Dropdown.qml"):
            self.assertNotRegex((ROOT / name).read_text(), r'"#[0-9a-fA-F]{3,8}"', name)


if __name__ == "__main__":
    unittest.main()
