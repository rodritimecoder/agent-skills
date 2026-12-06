import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import decision_model

PNG = b"\x89PNG\r\n\x1a\n" + b"pixels"


class TestPayloadImages(unittest.TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        handle.write(PNG)
        handle.close()
        self.image = Path(handle.name)
        self.addCleanup(self.image.unlink)

    def build(self, model_id, question=None):
        with patch.object(decision_model, "served_model", return_value=model_id):
            return decision_model.build_payload(
                "a desk photo",
                question or {"type": "noul", "instructions": "Is there a blue mug?"},
                self.image,
            )

    def test_h2o_plain_question_sends_a_top_level_image(self):
        payload = self.build("h2oai/h2o-lightning-4b")
        self.assertEqual(len(payload["images"]), 1)
        self.assertTrue(payload["images"][0].startswith("data:image/png;base64,"))
        self.assertNotIn("assets", payload)
        self.assertNotIn("image", payload["questions"]["q"])

    def test_h2o_without_image_has_no_images_key(self):
        with patch.object(decision_model, "served_model", return_value="h2oai/h2o-lightning-4b"):
            payload = decision_model.build_payload("ctx", {"type": "noul", "instructions": "?"}, None)
        self.assertNotIn("images", payload)

    def test_valen_keeps_inline_data_urls_in_state_messages(self):
        payload = self.build("Valen-Decision-1.5-0.8B")
        content = payload["state"]["messages"][0]["content"]
        self.assertEqual(content[0]["type"], "image_url")
        self.assertTrue(content[0]["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertNotIn("images", payload)


if __name__ == "__main__":
    unittest.main()
