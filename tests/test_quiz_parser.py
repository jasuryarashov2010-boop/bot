import unittest
from pathlib import Path

from app.services.quiz_parser import parse_quiz_text, QuizFileError


class QuizParserTests(unittest.TestCase):
    def test_sample_file_parses(self):
        text = Path("sample_quiz.txt").read_text(encoding="utf-8")
        quiz = parse_quiz_text(text)
        self.assertEqual(quiz.work_title, "Oq Kema")
        self.assertEqual(len(quiz.questions), 2)
        self.assertEqual(quiz.questions[0].correct_index, 0)

    def test_rejects_missing_correct_answer(self):
        text = """TEST: Test\nSAVOL 1:\nSavol matni?\nA) Bir\nB) Ikki\n"""
        with self.assertRaises(QuizFileError):
            parse_quiz_text(text)

    def test_rejects_non_contiguous_question_numbers(self):
        text = """TEST: Test\nSAVOL 2:\nSavol matni?\nA) Bir\nB) Ikki\nTOGRI_JAVOB: A\n"""
        with self.assertRaises(QuizFileError):
            parse_quiz_text(text)


if __name__ == "__main__":
    unittest.main()
