from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(slots=True)
class ParsedQuestion:
    number: int
    question: str
    options: list[str]
    correct_index: int
    explanation: str = ""


@dataclass(slots=True)
class ParsedQuiz:
    title: str
    work_title: str
    author: str
    questions: list[ParsedQuestion]


class QuizFileError(ValueError):
    pass


HEADER_RE = re.compile(r"^(TEST|ASAR|MUALLIF)\s*:\s*(.*)$", re.IGNORECASE)
QUESTION_RE = re.compile(r"^SAVOL\s*(\d+)\s*:\s*$", re.IGNORECASE)
OPTION_RE = re.compile(r"^([A-L])\s*[\)\.]\s*(.+)$", re.IGNORECASE)
ANSWER_RE = re.compile(r"^TOGRI_JAVOB\s*:\s*([A-L])\s*$", re.IGNORECASE)
EXPLANATION_RE = re.compile(r"^IZOH\s*:\s*(.*)$", re.IGNORECASE)


def parse_quiz_text(text: str, max_questions: int = 100) -> ParsedQuiz:
    if not text.strip():
        raise QuizFileError("TXT fayl bo‘sh.")

    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    headers = {"TEST": "", "ASAR": "", "MUALLIF": ""}
    first_question_index = None

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if QUESTION_RE.match(stripped):
            first_question_index = idx
            break
        if not stripped:
            continue
        match = HEADER_RE.match(stripped)
        if match:
            key, value = match.groups()
            headers[key.upper()] = value.strip()
        else:
            raise QuizFileError(f"{idx + 1}-qatorda noma’lum sarlavha: {stripped[:60]}")

    if first_question_index is None:
        raise QuizFileError("Faylda SAVOL 1: ko‘rinishidagi savol topilmadi.")

    chunks: list[list[str]] = []
    current: list[str] = []
    for line in lines[first_question_index:]:
        if line.strip() == "---":
            if current:
                chunks.append(current)
                current = []
        else:
            current.append(line)
    if current:
        chunks.append(current)

    parsed: list[ParsedQuestion] = []
    seen_numbers: set[int] = set()
    seen_questions: set[str] = set()

    for chunk in chunks:
        chunk = [line.strip() for line in chunk]
        while chunk and not chunk[0]:
            chunk.pop(0)
        while chunk and not chunk[-1]:
            chunk.pop()
        if not chunk:
            continue
        qmatch = QUESTION_RE.match(chunk[0])
        if not qmatch:
            raise QuizFileError(f"Savol bloki noto‘g‘ri boshlangan: {chunk[0][:60]}")
        number = int(qmatch.group(1))
        if number in seen_numbers:
            raise QuizFileError(f"{number}-savol raqami takrorlangan.")
        seen_numbers.add(number)

        question_lines: list[str] = []
        options: list[tuple[str, str]] = []
        answer_letter: str | None = None
        explanation_lines: list[str] = []
        in_explanation = False
        for line in chunk[1:]:
            if not line:
                if in_explanation:
                    explanation_lines.append("")
                elif question_lines:
                    question_lines.append("")
                continue
            answer_match = ANSWER_RE.match(line)
            if answer_match:
                answer_letter = answer_match.group(1).upper()
                in_explanation = False
                continue
            explanation_match = EXPLANATION_RE.match(line)
            if explanation_match:
                in_explanation = True
                explanation_lines.append(explanation_match.group(1).strip())
                continue
            option_match = OPTION_RE.match(line)
            if option_match and not in_explanation:
                options.append((option_match.group(1).upper(), option_match.group(2).strip()))
                continue
            if in_explanation:
                explanation_lines.append(line)
            elif answer_letter is None:
                question_lines.append(line)
            else:
                raise QuizFileError(f"{number}-savolda TOGRI_JAVOB dan keyin ortiqcha matn bor.")

        question = " ".join(part for part in question_lines if part).strip()
        if not question:
            raise QuizFileError(f"{number}-savolda savol matni yo‘q.")
        if len(question) > 300:
            raise QuizFileError(f"{number}-savol {len(question)} belgi. Telegram limiti 300.")
        if not 2 <= len(options) <= 12:
            raise QuizFileError(f"{number}-savolda 2 tadan 12 tagacha variant bo‘lishi kerak.")

        labels = [label for label, _ in options]
        expected = [chr(ord("A") + i) for i in range(len(options))]
        if labels != expected:
            raise QuizFileError(f"{number}-savol variantlari A, B, C... tartibida bo‘lishi kerak.")
        option_texts = [value for _, value in options]
        for value in option_texts:
            if not value:
                raise QuizFileError(f"{number}-savolda bo‘sh javob varianti bor.")
            if len(value) > 100:
                raise QuizFileError(f"{number}-savolda variant 100 belgidan oshgan.")
        if answer_letter is None:
            raise QuizFileError(f"{number}-savolda TOGRI_JAVOB ko‘rsatilmagan.")
        correct_index = ord(answer_letter) - ord("A")
        if correct_index >= len(option_texts):
            raise QuizFileError(f"{number}-savolda to‘g‘ri javob varianti mavjud emas.")
        explanation = " ".join(part for part in explanation_lines if part).strip()
        if len(explanation) > 200:
            raise QuizFileError(f"{number}-savol izohi 200 belgidan oshgan.")
        normalized = question.casefold()
        if normalized in seen_questions:
            raise QuizFileError(f"{number}-savol matni takrorlangan.")
        seen_questions.add(normalized)

        parsed.append(ParsedQuestion(number, question, option_texts, correct_index, explanation))

    if not parsed:
        raise QuizFileError("Hech qanday savol o‘qilmadi.")
    if len(parsed) > max_questions:
        raise QuizFileError(f"Savollar soni {max_questions} tadan oshmasligi kerak.")
    parsed.sort(key=lambda item: item.number)
    expected_numbers = list(range(1, len(parsed) + 1))
    actual_numbers = [item.number for item in parsed]
    if actual_numbers != expected_numbers:
        raise QuizFileError("Savol raqamlari 1 dan boshlab uzluksiz ketma-ketlikda bo‘lishi kerak.")

    title = headers["TEST"] or headers["ASAR"] or "Adabiy test"
    work_title = headers["ASAR"]
    author = headers["MUALLIF"]
    for label, value in (("TEST", title), ("ASAR", work_title), ("MUALLIF", author)):
        if len(value) > 160:
            raise QuizFileError(f"{label} maydoni 160 belgidan oshmasligi kerak.")
    return ParsedQuiz(title, work_title, author, parsed)
