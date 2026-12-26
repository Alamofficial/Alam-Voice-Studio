"""Test the offline text pipeline with no voice recording or model files."""
from pathlib import Path
import json
import subprocess
import sys
import unittest

from pronunciation import normalize
from voice_engine import script_parts


class TextTests(unittest.TestCase):
    def test_mixed_script(self):
        self.assertEqual(normalize("Aaj kahani shuru hai.", "hinglish"), "आज कहानी शुरू है.")
        self.assertEqual(normalize("मेरी कहानी", "hindi"), "मेरी कहानी")

    def test_english(self):
        self.assertEqual(normalize("My story.\r\nScene 2", "en"), "My story.\nScene 2")

    def test_split(self):
        text = " ".join(["कहानी"] * 65)
        pieces = script_parts(text)
        self.assertEqual(" ".join(pieces), text)
        self.assertTrue(all(0 < len(p.split()) <= 29 for p in pieces))
        self.assertEqual(script_parts(" \n  "), [])

    def test_desktop_protocol(self):
        worker = Path(__file__).with_name("desktop_worker.py")
        result = subprocess.run([sys.executable, "-B", str(worker)], text=True, capture_output=True,
                                input=json.dumps(dict(action="pronounce", mode="hinglish", text="Aaj hum")))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["text"], "आज हम")


if __name__ == "__main__":
    unittest.main()
