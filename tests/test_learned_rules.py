"""Правила из chat31598 доходят до разбора целиком и без коммитов."""
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import learned_rules as lr  # noqa: E402
from rules_core import check_r02  # noqa: E402


def msg(mid, text, author=23032, date="2026-12-01T10:00:00+03:00"):
    return {"id": mid, "author_id": author, "date": date, "text": text}


def proposal(pid, now, rule="R03"):
    return (
        f"[AI-FB]#{pid} НА УТВЕРЖДЕНИИ\nproposal: P{pid}\nСущность: x\nПравило: {rule}\n"
        f"БЫЛО: «старое «в кавычках»»\nСТАЛО: «{now}»\nДостаточно ОДНОГО из ролей: [USER=1]"
    )


def approve(pid):
    return f"[AI-FB]#{pid} СТАТУС: УТВЕРЖДЕНО (правило R03, 2026-12-01) — утвердил [11822]"


class TestParse(unittest.TestCase):
    def test_nested_quotes_are_not_cut(self):
        # Старый парсер обрывал текст на «Сервис ПроДокторов
        text = "Номер агрегатора («Сервис ПроДокторов») — не ошибка КЦ.\nВторая строка «тоже»."
        approved, _, broken = lr.parse([msg(1, proposal(500, text)), msg(2, approve(500))])
        self.assertEqual(approved[0]["text"], text)
        self.assertEqual(broken, [])

    def test_only_approved(self):
        approved, pending, _ = lr.parse([
            msg(1, proposal(1, "a")), msg(2, "[AI-FB]#1 ЗАМЕНЁН → P2"),
            msg(3, proposal(2, "b")), msg(4, approve(2)),
            msg(5, proposal(3, "c")), msg(6, "[AI-FB]#3 СТАТУС: ОТКЛОНЕНО (причина: «нет», 2026-12-01)"),
            msg(7, proposal(4, "d")),
        ])
        self.assertEqual([r["text"] for r in approved], ["b"])
        self.assertEqual(pending, ["4"])

    def test_human_cannot_approve_by_text(self):
        approved, pending, _ = lr.parse([msg(1, proposal(1, "a")), msg(2, approve(1), author=68)])
        self.assertEqual((approved, pending), ([], ["1"]))

    def test_approved_without_text_is_reported(self):
        self.assertEqual(lr.parse([msg(1, approve(9))])[2], ["9"])


class TestWriteActive(unittest.TestCase):
    def run_with(self, call):
        with tempfile.TemporaryDirectory() as d:
            note = lr.write_active(call, Path(d))
            return note, (Path(d) / lr.OUT_NAME).read_text(encoding="utf-8")

    def test_new_added_included_skipped(self):
        _, included = lr.base_meta(lr.BASE.read_text(encoding="utf-8"))
        old = min(included)
        messages = [
            msg(1, proposal(old, "УЖЕ СВЕДЕНО")), msg(2, approve(old)),
            msg(3, proposal(99, "НОВОЕ")), msg(4, approve(99)),
        ]
        note, text = self.run_with(lambda m, p: {"result": {"messages": [] if p.get("LAST_ID") else messages}})
        self.assertIn("НОВОЕ", text)
        self.assertNotIn("УЖЕ СВЕДЕНО", text)
        self.assertIn("новых=1", note)

    def test_chat_down_keeps_base(self):
        def boom(m, p):
            raise RuntimeError("нет связи")
        note, text = self.run_with(boom)
        self.assertEqual(text, lr.BASE.read_text(encoding="utf-8"))
        self.assertIn("ВНИМАНИЕ", note)

    def test_paging_stops_at_since(self):
        pages = {None: [msg(20, "x"), msg(19, "x")], 19: [msg(18, "x"), msg(17, "x", date="2026-01-01T00:00:00+03:00")]}
        got = lr.fetch_messages(lambda m, p: {"result": {"messages": pages[p.get("LAST_ID")]}}, datetime(2026, 9, 3))
        self.assertEqual([m["id"] for m in got], [18, 19, 20])


class TestR02Channels(unittest.TestCase):
    def lead(self, calls, connector="wazzup_whatsapp", messages=1):
        return {
            "groups": ["B"], "status_id": "6", "phone": [{"VALUE": "+70000000000"}], "assigned_by_id": "5",
            "calls": [{"type": "2"}] * calls,
            "chats": [{"connector": connector, "messages": [{"author_id": "5"}] * messages}],
        }

    def test_any_channel_counts(self):
        self.assertTrue(check_r02(self.lead(3), {})["ok"])

    def test_call_still_required(self):
        self.assertFalse(check_r02(self.lead(0, "telegram", 3), {})["ok"])

    def test_less_than_three(self):
        self.assertFalse(check_r02(self.lead(1), {})["ok"])


if __name__ == "__main__":
    unittest.main()
