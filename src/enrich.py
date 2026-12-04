"""
富化层：英文标题 -> 中文标题 + 中文摘要 + 战略分析。

关键设计：【一次调用同时产出三个字段】。

v2 改动：
  - 新增 strategic_analysis 字段：针对该机构/集团的新闻，
    分析其在战略和未来发展布局上的意义
  - 拆分事件标题和事件摘要为独立字段，表格更清晰
  - 来源列用中文媒体名（site.py 中的 _domain_to_cn 处理）

新版：
  - 一次调用出 title_zh + summary_zh + strategic_analysis
  - 只对【最终入库】的条目调用（筛选已在上游完成）
  - 数据算一次，三个 tab 前端过滤同一份 -> 不重复
  - 并发 8 路
  - 失败就是失败，绝不回退成英文
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Tuple

from llm import LLMError, chat_json

_SYS = "你是医疗行业情报翻译。只输出 JSON，不要解释，不要 markdown 代码块。"

_TPL = """把这条医疗行业新闻处理成中文情报条目。

原标题：{title}
原摘要：{snippet}
涉及机构：{entity}

要求：
- title_zh：标题的中文翻译。保留机构名的通用中文译名（如 Mount Elizabeth Hospital -> 伊丽莎白医院）；
  没有通用译名的机构名保留英文原文。不要加书名号，不要意译发挥，不超过 40 字。
- summary_zh：2 句以内的中文摘要，说清「谁、做了什么、有什么影响」。
  只依据原摘要，不要脑补原文没有的信息。不超过 80 字。
- strategic_analysis：1-2 句中文战略分析，针对该机构/集团的战略方向和未来发展布局，
  评估此事件的战略意义。考虑：该事件如何影响其市场地位、扩张策略、竞争格局或运营能力。
  如果涉及IHH集团，从集团整体视角分析。不超过 60 字。

只输出：
{{"title_zh":"...","summary_zh":"...","strategic_analysis":"..."}}"""


def _has_cn(s: str) -> bool:
    return any("\u4e00" <= c <= "\u9fff" for c in (s or ""))


def _one(item: Dict[str, Any], model: str, timeout: int) -> Dict[str, str]:
    v = chat_json(
        _TPL.format(
            title=item.get("title", ""),
            snippet=(item.get("snippet", "") or "")[:600],
            entity=item.get("matched_entity") or "（行业动态，无特定机构）",
        ),
        system=_SYS, model=model, timeout=timeout,
    )
    t, s, a = (v.get("title_zh") or "").strip(), (v.get("summary_zh") or "").strip(), (v.get("strategic_analysis") or "").strip()
    if not t or not s:
        raise LLMError(f"字段缺失: title_zh={t!r} summary_zh={s!r}")
    # 校验真的产出了中文 —— 旧 summarize_text 就是靠这道校验，
    # 但它校验失败后 except: pass 回退成英文；这里失败就抛。
    if not _has_cn(t) or not _has_cn(s):
        raise LLMError(f"产出里没有中文: {t!r} / {s!r}")
    # strategic_analysis 允许为空（行业动态类新闻可能无明确战略含义）
    if a and not _has_cn(a):
        raise LLMError(f"战略分析没有中文: {a!r}")
    return {"title_zh": t, "summary_zh": s, "strategic_analysis": a}


def run(items: List[Dict[str, Any]], model: str = "qwen-plus",
        max_workers: int = 8, timeout: int = 60
        ) -> Tuple[List[Dict[str, Any]], List[Tuple[str, str]]]:
    """
    原地写入 title_zh / summary_zh / strategic_analysis。
    返回 (成功的条目, 失败列表[(标题, 错误)])。

    失败的条目【不入库】—— 一条标题是英文的记录混进给高层看的表里，
    比少一条更糟。失败会计入统计，失败率过高时上游应该红灯。
    """
    if not items:
        return [], []

    ok, failed = [], []

    def work(it):
        return it, _one(it, model, timeout)

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = [ex.submit(work, it) for it in items]
        for f in as_completed(futs):
            try:
                it, v = f.result()
            except LLMError as e:
                failed.append(("(未知)", str(e)[:120]))
                continue
            except Exception as e:
                failed.append(("(未知)", f"{type(e).__name__}: {e}"[:120]))
                continue
            it.update(v)
            ok.append(it)

    return ok, failed
