import unittest
from checks.bank_score import score, STATES, ARMS


class BankScore(unittest.TestCase):
    def setUp(self):
        self.records = [dict(row=r,step=s,arm=a,attempt=n,prefix_ok=True,matched=True,
            execution_sha256="a",replay_sha256="a",generated=84,reads=[],success=False,
            error="TypeError: example",review="",candidate_sha256="x",prompt_sha256="y")
            for r,s in STATES for a in ARMS for n in (1,2)]

    def test_count_states_once_and_require_correct_read(self):
        for record in self.records[:3]:
            record.update(success=True,review="verified operation",error="")
        for record in self.records[:2]:
            record["reads"]=["dataset/Bank/telemetry/2021_03_06/metric/metric_container.csv"]
        _, summary = score(self.records)
        self.assertEqual(summary["K"]["within"],1)
        self.assertEqual(summary["K+V"]["within"],0)
        self.assertEqual(summary["K+V"]["clean_exits"],1)

    def test_incomplete_or_unverified_is_not_a_negative_result(self):
        for records in (self.records[1:], self.records+[self.records[0]]):
            with self.assertRaises(ValueError):
                score(records)
        for key,value in (("prefix_ok",False),("generated",2049),("replay_sha256","b"),("prompt_sha256","z")):
            with self.assertRaises(ValueError):
                score([dict(self.records[0],**{key:value})]+self.records[1:])
