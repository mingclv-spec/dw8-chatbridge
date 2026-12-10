import os
import sqlite3
import unittest
from unittest.mock import patch
from ai_budget import reserve

class BudgetTests(unittest.TestCase):
    def test_budget(self):
        with sqlite3.connect(":memory:") as c, patch.dict(os.environ,{"CHATBRIDGE_AI_DAILY_REQUESTS":"2","CHATBRIDGE_AI_DAILY_TOKENS":"100"}):
            self.assertTrue(reserve(c,"dw8",60,now=0))
            c.commit()
            self.assertFalse(reserve(c,"xmodel",41,now=0))
            c.commit()
            self.assertTrue(reserve(c,"xmodel",40,now=0))
            c.commit()
            self.assertFalse(reserve(c,"ultraai",1,now=0))
            c.commit()
            self.assertTrue(reserve(c,"ultraai",100,now=86400))
