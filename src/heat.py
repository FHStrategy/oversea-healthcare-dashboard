"""
每家医疗集团的当日搜索热度。

统计每家集团当日的新闻条数，并用 LLM 生成一个热度标签（🔥🔥🔥/🔥🔥/🔥/—）。
热度 = 新闻条数 + 新闻重要性（由 LLM 综合判断）。

输出写入 data/heat_map.json，格式：
{
  "date": "2026-12-04",
  "entities": [
    {
      "name": "IHH Healthcare",
      "country": "新加坡",
      "group": "IHH Healthcare",
      "news_count": 3,
      "heat_level": "🔥🔥🔥",
      "heat_note": "多家子公司有扩张动作"
    },
    ...
  ]
}
"""

import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

from llm import LLMError, chat_json

CST = timezone(timedelta(hours=8))

_SYS = "你是医疗行业情报分析师。只输出 JSON，不要解释，不要 markdown 代码块。"

_TPL = """以下是「{entity}」（{country}）今日的新闻动态列表，共 {count} 条。
请综合判断该机构今日的"搜索热度"等级和简要说明。

新闻列表：
{news_list}

热度等级（选一个）：
- 🔥🔥🔥 高热度：有重大事件（并购、上市、政策影响、重大扩张等）
- 🔥🔥 中热度：有值得关注的动态但不算重大
- 🔥 低热度：只有一般性新闻
- — 无新闻

只输出：
{{"heat_level": "...", "heat_note": "不超过20字的中文说明"}}
"""


def generate(items: List[Dict[str, Any]], sources: Dict[str, Any],
             model: str = "qwen-plus") -> Dict[str, Any]:
    """
    计算每家集团的当日搜索热度。

    返回 {"date": "YYYY-MM-DD", "entities": [...]}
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

    # 按机构统计新闻条数
    entity_counts = Counter()
    entity_items = {}
    for it in today_items:
        ent = it.get("matched_entity")
        if ent:
            entity_counts[ent] += 1
            entity_items.setdefault(ent, []).append(it)

    # 构建 emap
    emap = {e["name"]: e for e in sources["entities"]}

    entities_result = []
    # 遍历所有配置的机构（包括今天没新闻的，标"—"）
    for e in sources["entities"]:
        name = e["name"]
        count = entity_counts.get(name, 0)
        country = e.get("country", "")
        group = e.get("group") or ""

        if count == 0:
            entities_result.append({
                "name": name,
                "country": country,
                "group": group,
                "news_count": 0,
                "heat_level": "—",
                "heat_note": "",
            })
            continue

        # 有新闻的机构，调 LLM 判断热度
        its = entity_items[name]
        news_lines = []
        for i, it in enumerate(its, 1):
            title = it.get("title_zh") or it.get("title", "")
            summary = it.get("summary_zh", "")
            evt = it.get("event_type", "")
            news_lines.append(f"{i}. [{evt}] {title} —— {summary}")

        news_list = "\n".join(news_lines[:15])

        prompt = _TPL.format(
            entity=name,
            country=country,
            count=count,
            news_list=news_list,
        )

        try:
            result = chat_json(prompt, system=_SYS, model=model, timeout=30)
            heat_level = result.get("heat_level", "🔥").strip()
            heat_note = result.get("heat_note", "").strip()
        except LLMError:
            # LLM 失败时按条数给默认等级
            if count >= 3:
                heat_level = "🔥🔥🔥"
            elif count >= 2:
                heat_level = "🔥🔥"
            else:
                heat_level = "🔥"
            heat_note = ""

        entities_result.append({
            "name": name,
            "country": country,
            "group": group,
            "news_count": count,
            "heat_level": heat_level,
            "heat_note": heat_note,
        })

    # 按新闻条数降序排列
    entities_result.sort(key=lambda x: x["news_count"], reverse=True)

    return {"date": today_str, "entities": entities_result}


def write(heat: Dict[str, Any], out_path) -> None:
    import json as _j
    from pathlib import Path
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(_j.dumps(heat, ensure_ascii=False, indent=2), encoding="utf-8")
