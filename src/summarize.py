"""
每日要点总结：按国家/集团切分，对当日新闻生成 2-3 句要点。

调用 LLM 一次，传入一个板块的全部当日新闻标题+摘要，
让它输出该板块的要点总结。每个板块独立调用，互不干扰。

输出写入 data/daily_summary.json，格式：
{
  "date": "2026-12-04",
  "boards": {
    "IHH集团": "IHH旗下Fortis Healthcare在印度...",
    "新加坡": "...",
    ...
  }
}
"""

import json
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from llm import LLMError, chat_json

CST = timezone(timedelta(hours=8))

_SYS = "你是医疗行业情报分析师。只输出 JSON，不要解释，不要 markdown 代码块。"

_TPL = """以下是「{board}」板块今日（{date}）的医疗行业动态新闻列表。
请基于这些新闻，用中文写一段 2-3 句话的要点总结，突出最重要的动态和趋势。

新闻列表：
{news_list}

要求：
- 只依据上面列出的新闻，不要脑补
- 2-3 句话，不超过 120 字
- 开头直接说重点，不要"今日该板块..."这种套话
- 如果新闻涉及具体机构名，用中文名（有通用译名的用译名，没有的保留英文）

只输出：
{{"summary": "..."}}
"""


def _board_of(item: Dict[str, Any], emap: Dict[str, Any], default: str = "其他") -> str:
    e = emap.get(item.get("matched_entity") or "")
    if e:
        return "IHH集团" if e.get("group") == "IHH Healthcare" else e.get("country", default)
    return item.get("board") or default


def generate(items: List[Dict[str, Any]], sources: Dict[str, Any],
             model: str = "qwen-plus") -> Dict[str, Any]:
    """
    对当日新闻按板块生成要点总结。

    返回 {"date": "YYYY-MM-DD", "boards": {板块名: 总结文本}}
    """
    now = datetime.now(CST)
    today_str = now.strftime("%Y-%m-%d")
    today_midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)

    # 筛出今日新闻
    today_items = []
    for it in items:
        pa = it.get("published_at")
        if not pa:
            continue
        try:
            dt = datetime.fromisoformat(pa).astimezone(CST)
            if dt >= today_midnight:
                today_items.append(it)
        except Exception:
            continue

    if not today_items:
        return {"date": today_str, "boards": {}}

    boards = sources.get("boards", [])
    emap = {e["name"]: e for e in sources["entities"]}

    # 按板块分组
    by_board = defaultdict(list)
    for it in today_items:
        board_name = _board_of(it, emap)
        by_board[board_name].append(it)

    summaries = {}
    for b in boards:
        bname = b["name"]
        its = by_board.get(bname, [])
        if not its:
            continue

        # 构建新闻列表文本
        news_lines = []
        for i, it in enumerate(its, 1):
            title = it.get("title_zh") or it.get("title", "")
            summary = it.get("summary_zh", "")
            entity = it.get("matched_entity") or ""
            news_lines.append(f"{i}. [{entity}] {title} —— {summary}")

        news_list = "\n".join(news_lines[:20])  # 限制最多 20 条，避免 token 过长

        prompt = _TPL.format(
            board=bname,
            date=today_str,
            news_list=news_list,
        )

        try:
            result = chat_json(prompt, system=_SYS, model=model, timeout=30)
            summary_text = result.get("summary", "").strip()
            if summary_text:
                summaries[bname] = summary_text
        except LLMError as e:
            # 单个板块失败不影响其他板块
            summaries[bname] = f"⚠️ 总结生成失败: {e}"

    return {"date": today_str, "boards": summaries}


def write(summary: Dict[str, Any], out_path) -> None:
    """写入 data/daily_summary.json"""
    import json as _j
    from pathlib import Path
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(_j.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
