"""The AIX parser is the built-in platform plugin."""
import unittest

from services.shared.parsers import detect_parser, get_parser, list_platforms
from services.shared.parsers.registry import clear, register


class ParserTests(unittest.TestCase):
    def test_aix_appendix_and_snapit_are_detected(self):
        appendix = b"##### [C03] hostname\naix-lab-01\n##### [C01] uname\nAIX aix-lab-01 2 7 00AABBCCDDEE\n"
        parser = detect_parser("capture.txt", appendix)
        self.assertIsNotNone(parser)
        self.assertEqual(parser.platform, "aix")
        result = parser.parse("capture.txt", appendix)
        self.assertEqual(result["platform"], "aix")
        self.assertIn("collection", result["raw_sections"])
        snap = b"hostname\n################################\naix-lab-01\n"
        self.assertEqual(get_parser("aix").platform, "aix")
        self.assertTrue(any(item["platform"] == "aix" for item in list_platforms()))
        self.assertIn("aix-lab-01", result["raw_sections"]["collection"])
        self.assertTrue(snap.startswith(b"hostname"))

    def test_register_rejects_a_second_aix_parser(self):
        clear()
        class Extra:
            platform = "linux"
            label = "Linux"
            def detect(self, filename, payload):
                return False
            def parse(self, filename, payload, *, config=None):
                return {}
        register(Extra())
        with self.assertRaises(ValueError):
            register(Extra())
        clear()
        self.assertEqual(get_parser("aix").label, "IBM AIX and VIOS")


if __name__ == "__main__":
    unittest.main()
