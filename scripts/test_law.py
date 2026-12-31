import unittest
from unittest.mock import patch

import law
import verify_citations as v


class LawTest(unittest.TestCase):
    def test_versions(self):
        future = "제47조(가입) 3만원 [시행일: 2027. 5. 27.] 제47조 "
        current = "제47조(대불) 2만원"
        for text in (future + "제5장 보상 [시행일: 2027. 5. 27.] " + current, current + " " + future):
            self.assertEqual(v.article(text + " 제48조(제공)", "제47조"), current)
            versions = list(v.article_versions(text, "제47조"))
            self.assertCountEqual(versions, [(None, current), ("2027. 5. 27.", future.strip())])
        self.assertIsNone(v.article(future, "제47조"))
        self.assertIsNone(v.article(current, "제47조의2"))

    def test_scheduled_citation(self):
        future = "제1조(예정) 90일 [시행일: 2027. 4. 22.] 제1조"
        current = "제1조(현행) 30일"
        for text in (future, future + " " + current):
            self.assertEqual(v.cited_article(text, "제1조", "**2027-04-22부터** 시행"), (future, "2027-04-22"))
            self.assertEqual(v.cited_article(text, "제1조", "2027-04-23부터 시행"), (None, None))
        self.assertEqual(v.cited_article(future, "제1조", "시행 뒤"), (None, None))
        self.assertEqual(v.cited_article(future + " " + current, "제1조", ""), (current, None))

    @patch.object(v, "prec_text", return_value="【판시사항】 원문")
    def test_precedent(self, fetch):
        for number, query in (("precSeq=166779", "precSeq=166779"), ("2020도6085", "evtNo=2020도6085")):
            self.assertEqual(law.prec(number), "【판시사항】 원문")
            fetch.assert_called_with("https://www.law.go.kr/LSW/precInfoP.do?" + query)
        fetch.return_value = ""
        self.assertIn("precSeq=", law.prec("2012다12115"))
