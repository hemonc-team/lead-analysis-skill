#!/usr/bin/env python3
"""Правила из обратной связи: chat31598 → .run/latest/rules_active.md.

Менеджер жмёт «Не согласен», бот предлагает правило, руководитель утверждает его в чате.
Источник истины — сам чат, поэтому новое правило действует со следующего прогона
без коммитов и мержей. База (references/learned_rules.md) хранит уже сведённые правила:
в её шапке перечислены учтённые предложения и дата, с которой читать чат.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Callable

CHAT = "chat31598"
BOT_ID = "23032"
BASE = Path(__file__).resolve().parent / "references" / "learned_rules.md"
OUT_NAME = "rules_active.md"
MAX_PAGES = 300

RE_MARK = re.compile(r"\[AI-FB\]#(\d+)\s+(НА УТВЕРЖДЕНИИ|СТАТУС: УТВЕРЖДЕНО|СТАТУС: ОТКЛОНЕНО|ЗАМЕНЁН)")
RE_RULE = re.compile(r"^Правило:\s*(.+)$", re.M)
# Внутри правила бывают свои «кавычки», поэтому берём текст до служебной строки, а не до первой ».
RE_NOW = re.compile(r"^СТАЛО:\s*[«\"](.*)[»\"]\s*(?=^Достаточно ОДНОГО|\Z)", re.S | re.M)


def base_meta(text: str) -> tuple[datetime, set[str]]:
    since = re.search(r"<!--\s*since:\s*(\S+)\s*-->", text)
    included = re.search(r"<!--\s*included:\s*([\d\s]*)-->", text)
    if not since or not included:
        raise ValueError("в learned_rules.md нет строк since/included")
    return datetime.fromisoformat(since.group(1)), set(included.group(1).split())


def fetch_messages(call: Callable[..., dict], since: datetime) -> list[dict]:
    """Все сообщения чата новее since, по возрастанию id."""
    out: list[dict] = []
    last_id = None
    for _ in range(MAX_PAGES):
        params: dict = {"DIALOG_ID": CHAT, "LIMIT": 50}
        if last_id:
            params["LAST_ID"] = last_id
        batch = (call("im.dialog.messages.get", params).get("result") or {}).get("messages") or []
        if not batch:
            break
        fresh = [m for m in batch if datetime.fromisoformat(m["date"]).replace(tzinfo=None) >= since]
        out.extend(fresh)
        oldest = min(int(m["id"]) for m in batch)
        if len(fresh) < len(batch) or oldest == last_id:
            break
        last_id = oldest
    else:
        raise RuntimeError(f"чат длиннее {MAX_PAGES} страниц — обновите since в learned_rules.md")
    return sorted(out, key=lambda m: int(m["id"]))


def parse(messages: list[dict]) -> tuple[list[dict], list[str], list[str]]:
    """(утверждённые, ждут решения, утверждены без текста). Учитываются только сообщения бота."""
    proposals: dict[str, dict] = {}
    status: dict[str, tuple[str, str]] = {}
    for m in messages:
        if str(m.get("author_id")) != BOT_ID:
            continue
        text = m.get("text") or ""
        mark = RE_MARK.search(text)
        if not mark:
            continue
        pid, kind = mark.groups()
        if kind == "НА УТВЕРЖДЕНИИ":
            now, rule = RE_NOW.search(text), RE_RULE.search(text)
            proposals[pid] = {
                "id": pid,
                "rule": rule.group(1).strip() if rule else "",
                "text": now.group(1).strip() if now else "",
            }
        else:
            status[pid] = (kind, str(m.get("date") or "")[:10])
    approved, broken = [], []
    for pid, (kind, day) in status.items():
        if kind != "СТАТУС: УТВЕРЖДЕНО":
            continue
        prop = proposals.get(pid)
        if prop and prop["text"]:
            approved.append({**prop, "date": day})
        else:
            broken.append(pid)
    return approved, [p for p in proposals if p not in status], broken


def render(base: str, new: list[dict]) -> str:
    if not new:
        return base
    lines = [
        base.rstrip(),
        "",
        "## Утверждено позже",
        "",
        "При противоречии с пунктами выше действует правило отсюда, из двух — более позднее.",
        "",
    ]
    for r in new:
        code = r["rule"] if re.fullmatch(r"[RFS]\d+", r["rule"]) else "новое"
        lines.append(f"- ({r['date']}, {code}) " + re.sub(r"\s*\n\s*", " ", r["text"]))
    return "\n".join(lines) + "\n"


def write_active(call: Callable[..., dict], out_dir: Path) -> str:
    """Записать rules_active.md, вернуть строку для лога. Чат недоступен → только база."""
    base = BASE.read_text(encoding="utf-8")
    new: list[dict] = []
    try:
        since, included = base_meta(base)
        approved, pending, broken = parse(fetch_messages(call, since))
        new = [r for r in approved if r["id"] not in included]
        missing = [p for p in broken if p not in included]
        note = f"learned_rules: новых={len(new)} ждут_утверждения={len(pending)}"
        if missing:
            note += f" ВНИМАНИЕ: утверждены, но текст не прочитан: {', '.join(missing)}"
    except Exception as exc:  # noqa: BLE001 — разбор лидов важнее, чем свежесть правил
        note = f"learned_rules: ВНИМАНИЕ, чат не прочитан, взята только база ({type(exc).__name__}: {exc})"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / OUT_NAME).write_text(render(base, new), encoding="utf-8")
    return note
