"""Manifest and translation files."""

from __future__ import annotations

import ast
import json
import re
import unittest

from _load import PKG


def keys(tree: dict, prefix: str = "") -> set[str]:
    out = set()
    for k, v in tree.items():
        path = f"{prefix}.{k}" if prefix else k
        out |= keys(v, path) if isinstance(v, dict) else {path}
    return out


def leaves(tree: dict, prefix: str = "") -> dict[str, str]:
    out = {}
    for k, v in tree.items():
        path = f"{prefix}.{k}" if prefix else k
        out.update(leaves(v, path) if isinstance(v, dict) else {path: v})
    return out


class PackageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.strings = json.loads((PKG / "strings.json").read_text(encoding="utf-8"))

    def test_manifest(self) -> None:
        m = json.loads((PKG / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(m["domain"], "gvm_light")
        self.assertTrue(m["config_flow"])
        self.assertRegex(m["version"], r"^\d+\.\d+\.\d+$")
        self.assertIn("bluetooth_adapters", m["dependencies"])

    def test_english_is_the_source(self) -> None:
        self.assertEqual(json.loads((PKG / "translations" / "en.json").read_text(encoding="utf-8")), self.strings)

    def test_every_language_has_the_same_keys_and_placeholders(self) -> None:
        source = leaves(self.strings)
        for path in (PKG / "translations").glob("*.json"):
            with self.subTest(language=path.stem):
                other = leaves(json.loads(path.read_text(encoding="utf-8")))
                self.assertEqual(set(other), set(source))
                for key, text in source.items():
                    self.assertEqual(set(re.findall(r"{\w+}", other[key])), set(re.findall(r"{\w+}", text)), key)

    def test_codes_used_in_python_are_translated(self) -> None:
        texts = keys(self.strings)
        code = "\n".join(p.read_text(encoding="utf-8") for p in PKG.glob("*.py"))
        for err in set(re.findall(r'errors\[[^\]]+\] = "(\w+)"', code)):
            self.assertTrue(any(k.endswith(f"error.{err}") for k in texts), err)
        for key in set(re.findall(r'translation_key="(\w+)"', code)):
            self.assertTrue(any(f".{key}." in k or k.startswith(f"exceptions.{key}") for k in texts), key)

    def test_python_files_parse(self) -> None:
        for path in PKG.glob("*.py"):
            with self.subTest(file=path.name):
                ast.parse(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
