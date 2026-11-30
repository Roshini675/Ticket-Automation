import unittest
from unittest.mock import Mock

from ai_analyzer import _extract_json, _validate
from email_reader import EmailReader
from sheet_writer import SheetWriter


class OfflineChecksTests(unittest.TestCase):
    def test_analyzer_accepts_fenced_json(self):
        result = _validate(
            _extract_json(
                """```json
                {"product":"Portal","sub_module":"Login","screen_page":"Home",
                "issue_type":"Error","issue_summary":"Cannot sign in","priority":"High",
                "confidence":95}
                ```"""
            )
        )
        self.assertEqual(result.confidence, 95)

    def test_email_reader_uses_stable_imap_uids(self):
        reader = EmailReader()
        connection = Mock()
        connection.uid.side_effect = [
            ("OK", [b"1"]),
            ("OK", [(b"metadata", b"Subject: Test\r\nFrom: User <u@example.com>\r\n\r\nBody")]),
        ]
        reader._conn = connection

        emails = reader.fetch_unread()

        self.assertEqual(len(emails), 1)
        self.assertEqual(connection.uid.call_args_list[0].args[0], "search")
        self.assertEqual(connection.uid.call_args_list[1].args[0], "fetch")

    def test_existing_message_id_prevents_duplicate_append(self):
        writer = SheetWriter()
        self.assertTrue(
            writer.has_ticket_for_message_id(
                "<message@example.com>", [{"Email Message ID": "<message@example.com>"}]
            )
        )
        self.assertFalse(writer.has_ticket_for_message_id("new@example.com", []))


if __name__ == "__main__":
    unittest.main()
