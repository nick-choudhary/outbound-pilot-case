import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from verify_fit import QUESTIONNAIRE, classify_soc2, same_site, to_text


class Soc2Labels(unittest.TestCase):
    cases = [
        ("We completed our SOC 2 Type II audit in March.", "type2"),
        ("Acme is SOC 2, Type 2 certified.", "type2"),
        ("Our Type II SOC 2 report is available under NDA.", "type2"),
        ("SOC 2 Type 2.", "badge_only"),
        ("We are working toward our SOC 2 Type II report.", "pending"),
        ("SOC 2 Type II is on our roadmap.", "pending"),
        ("AWS data centers maintain SOC 2 Type II reports.", "third_party"),
        ("Our hosting provider has a SOC 2 Type II report.", "unclear_owner"),
        ("We are SOC 2 Type I compliant.", "soc2_type_not_stated"),
        ("We are SOC 2 compliant.", "soc2_type_not_stated"),
        ("We encrypt data at rest.", "none"),
        ("We hold a SOC 1 Type II report.", "none"),
    ]

    def test_labels(self):
        for text, expected in self.cases:
            with self.subTest(text=text):
                self.assertEqual(classify_soc2(text)[0], expected)

    def test_own_claim_beats_vendor_claim(self):
        text = "AWS maintains SOC 2 Type II reports. We completed our own SOC 2 Type II audit."
        self.assertEqual(classify_soc2(text)[0], "type2")

    def test_sentence_beats_badge(self):
        self.assertEqual(classify_soc2("SOC 2 Type 2. We passed our SOC 2 Type 2 audit this year.")[0], "type2")


class SameSite(unittest.TestCase):
    def test_acquired_company_redirect_is_not_own_site(self):
        self.assertTrue(same_site("https://trust.acme.com/", "acme.com"))
        self.assertFalse(same_site("https://security-info.buyer.com/?product=acme", "acme.com"))


class Text(unittest.TestCase):
    def test_scripts_are_dropped(self):
        self.assertEqual(classify_soc2(to_text("<script>'SOC 2 Type II'</script><p>Hello</p>"))[0], "none")

    def test_questionnaire_phrases(self):
        self.assertTrue(QUESTIONNAIRE.search("respond to client due diligence questionnaires"))
        self.assertFalse(QUESTIONNAIRE.search("send a customer satisfaction questionnaire"))


if __name__ == "__main__":
    unittest.main()
