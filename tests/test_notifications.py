import os
import tempfile
import unittest
from unittest.mock import patch, Mock
from app import db, set_mode
from notification_worker import process_one

class NotificationTests(unittest.TestCase):
    def test_worker_uses_the_configured_channel(self):
        # The queue must go through notifier, not straight to WhatsApp: the
        # WhatsApp sender returns False whenever its Meta credentials are
        # blank, which silently parks every alert as a retry.
        import notifier
        from notification_worker import process_one
        self.assertIs(process_one.__defaults__[-1], notifier.notify)
    def test_retry(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"CHATBRIDGE_DB":tmp+"/test.db"}):
            with db() as c:
                c.execute("INSERT INTO conversations VALUES ('c','dw8','hash')")
                set_mode(c,"c","waiting")
                c.execute("INSERT INTO notification_queue(brand,conversation,due) VALUES ('dw8','c',100)")
            deliver=Mock(side_effect=[False,True])
            self.assertTrue(process_one(100,deliver))
            self.assertFalse(process_one(129,deliver))
            self.assertTrue(process_one(130,deliver))
            with db() as c:
                self.assertEqual(c.execute("SELECT state,attempts FROM notification_queue").fetchone(),("sent",2))
                c.execute("INSERT INTO notification_queue(brand,conversation,due) VALUES ('dw8','c',131)")
                set_mode(c,"c","closed")
            self.assertTrue(process_one(131,deliver))
            self.assertEqual(deliver.call_count,2)
            with db() as c:
                self.assertEqual(c.execute("SELECT state FROM notification_queue ORDER BY id DESC LIMIT 1").fetchone()[0],"cancelled")
