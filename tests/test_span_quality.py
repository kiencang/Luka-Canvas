"""Tests for source-span quality filters (searchable layer cleanup, untranslated-English hints)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from span_quality import (  # noqa: E402
    is_noise_span,
    looks_untranslated_english,
    searchable_untouched,
    untranslated_hints,
)


def _sp(sid: str, text: str, box=(0, 0, 100, 20), *, source="native", conf=None, keep=False) -> dict:
    sp = {"id": sid, "text": text, "box": list(box), "source": source, "likely_keep": keep}
    if conf is not None:
        sp["conf"] = conf
    return sp


class TestSpanQuality(unittest.TestCase):
    def test_low_confidence_ocr_speckle_is_noise(self) -> None:
        self.assertTrue(is_noise_span(_sp("S1", "a9", source="ocr", conf=15.7)))
        self.assertTrue(is_noise_span(_sp("S2", "J J", source="ocr", conf=20.0)))
        self.assertTrue(is_noise_span(_sp("S3", "Sees", source="ocr", conf=40.0)))
        self.assertTrue(is_noise_span(_sp("S4", "SRA", source="ocr", conf=55.0)))

    def test_real_ocr_text_numbers_and_native_text_survive(self) -> None:
        self.assertFalse(is_noise_span(_sp("S1", "SECTION II", source="ocr", conf=77.0)))
        self.assertFalse(is_noise_span(_sp("S2", "113.1", source="ocr", conf=22.0)))
        self.assertFalse(is_noise_span(_sp("S3", "M6x1.0", source="ocr", conf=50.0)))
        # Banner text read at low confidence but forming a long word run is real (seen on NSK gradient banners)
        self.assertFalse(is_noise_span(_sp("S5", "Click!Speedy,Applicablelseries", source="ocr", conf=18.3)))
        # Native spans carry no confidence and are never treated as OCR noise
        self.assertFalse(is_noise_span(_sp("S4", "aC", source="native")))

    def test_searchable_layer_drops_noise_and_stacked_duplicates(self) -> None:
        spans = [
            _sp("S1", "Pull side", (10, 10, 110, 30)),
            _sp("S2", "Pull side", (12, 11, 111, 30)),  # same text, same place: duplicate text layer
            _sp("S3", "Pull side", (500, 10, 600, 30)),  # same text elsewhere: legitimate
            _sp("S4", "zz", (200, 200, 230, 220), source="ocr", conf=10.0),
        ]
        self.assertEqual([s["id"] for s in searchable_untouched(spans)], ["S1", "S3"])

    def test_untranslated_hint_flags_english_words_not_codes(self) -> None:
        self.assertTrue(looks_untranslated_english(_sp("S1", "AB+Stroke")))
        self.assertTrue(looks_untranslated_english(_sp("S2", "Without magnet")))
        self.assertFalse(looks_untranslated_english(_sp("S3", "M6x1.0 Thru", keep=True)))
        self.assertFalse(looks_untranslated_english(_sp("S4", "F-ACQ12LB")))
        self.assertFalse(looks_untranslated_english(_sp("S5", "30 mm")))
        self.assertFalse(looks_untranslated_english(_sp("S6", "www.festo.com/catalog")))
        # Formulas, subscripts and tolerance symbols are not prose
        self.assertFalse(looks_untranslated_english(_sp("S8", "C iss")))
        self.assertFalse(looks_untranslated_english(_sp("S9", "V GS =0 V, I D =1 mA")))
        self.assertFalse(looks_untranslated_english(_sp("S10", "aaa")))
        self.assertTrue(looks_untranslated_english(_sp("S11", "Rev. \x032.1")))
        # Uncertain OCR is not reported as forgotten English
        self.assertFalse(looks_untranslated_english(_sp("S7", "Without magnet", source="ocr", conf=50.0)))

    def test_untranslated_hints_respect_limit_and_count(self) -> None:
        spans = [_sp(f"S{i}", f"Label number {i}", (0, i * 30, 100, i * 30 + 20)) for i in range(20)]
        pairs, total = untranslated_hints(spans, limit=5)
        self.assertEqual(len(pairs), 5)
        self.assertEqual(total, 20)


if __name__ == "__main__":
    unittest.main()
