"""
网页 sink（二代）。

在初代基础上新增三个板块：
  1. 每日要点总结（按国家/集团切分）
  2. 每家医疗集团的当日搜索热度
  3. 新闻表格视图（日期/事件类型/集团/事件要点/分析判断/来源/链接）

保留初代的全部功能：三个 tab、地图视图、排行榜、数据概览。
"""

import html
import json as _j
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

UTC = timezone.utc
CST = timezone(timedelta(hours=8))
TPL_DIR = Path(__file__).resolve().parent.parent.parent / "templates"

TABS = [("today", "📅 今天", 1), ("last3days", "📆 近3天", 3), ("lastweek", "📋 近1周", 7)]


def _e(s: Any) -> str:
    return html.escape(str(s or ""), quote=True)


def _rel(dt: datetime, now: datetime) -> str:
    d = now - dt
    sec = d.total_seconds()
    if sec < 60:
        return "刚刚"
    if sec < 3600:
        return f"{int(sec // 60)}分钟前"
    if sec < 86400:
        return f"{int(sec // 3600)}小时前"
    days = int(sec // 86400)
    if days == 1:
        return "昨天"
    if days < 7:
        return f"{days}天前"
    if days < 30:
        return f"{days // 7}周前"
    return dt.strftime("%Y-%m-%d")


def _board_of(item: Dict[str, Any], emap: Dict[str, Any], default: str) -> str:
    e = emap.get(item.get("matched_entity") or "")
    if e:
        return "IHH集团" if e.get("group") == "IHH Healthcare" else e.get("country", default)
    return item.get("board") or item.get("_query_owner") or default


def _news_item(it: Dict[str, Any], now: datetime) -> str:
    dt = datetime.fromisoformat(it["published_at"])
    tag = it.get("matched_entity") or it.get("event_type") or "行业动态"
    sea_cls = "" if it.get("matched_entity") else " sea-tag"
    review = ' <span class="date-tag">🔍待复核</span>' if it.get("needs_review") else ""
    return f"""
            <div class="news-item">
                <div class="news-meta">
                    <span class="entity-tag{sea_cls}">{_e(tag)}</span>
                    <span class="date-tag">{_e(_rel(dt, now))}</span>{review}
                </div>
                <h4 class="news-title"><a href="{_e(it.get('url'))}" target="_blank">{_e(it.get('title_zh') or it.get('title'))}</a></h4>
                <div class="news-summary">{_e(it.get('summary_zh'))}</div>
                <div class="news-meta"><span class="date-tag">{_e(it.get('event_type'))}</span><span class="date-tag">{_e((it.get('title') or '')[:110])}</span></div>
            </div>"""


def _groups(items: List[Dict], boards: List[Dict], emap: Dict, now: datetime) -> str:
    by_board = defaultdict(list)
    for it in items:
        by_board[_board_of(it, emap, "其他")].append(it)

    parts = []
    for b in boards:
        rows = by_board.get(b["name"], [])
        if not rows:
            continue
        by_ent = defaultdict(list)
        for it in rows:
            by_ent[it.get("matched_entity") or "__sea__"].append(it)

        secs = []
        for ent, its in sorted(by_ent.items(), key=lambda x: (x[0] == "__sea__", -len(x[1]))):
            is_sea = ent == "__sea__"
            head = "🌏 行业/卫生动态" if is_sea else f"📍 {_e(ent)}"
            secs.append(f"""
        <div class="entity-section{' sea-health-section' if is_sea else ''}">
            <div class="entity-header">
                <h3>{head} ({len(its)} 条)</h3>
            </div>
{''.join(_news_item(i, now) for i in its)}
        </div>""")

        parts.append(f"""
    <div class="group-section">
        <div class="group-header">
            <h2>{b['flag']} {_e(b['name'])}</h2>
            <span class="count">{len(rows)} 条动态</span>
        </div>
{''.join(secs)}
    </div>""")

    return "".join(parts) or """
    <div class="empty-state"><div class="icon">📭</div><div>该时间段暂无动态</div></div>"""


def _ranking(items: List[Dict], title: str) -> str:
    cnt = Counter(i["matched_entity"] for i in items if i.get("matched_entity"))
    if not cnt:
        return f"""
            <div class="ranking-section">
                <div class="ranking-title">{title}</div>
                <div class="ranking-empty">暂无机构动态</div>
            </div>"""
    top = cnt.most_common(8)
    mx = top[0][1]
    rows = "".join(f"""
                    <div class="ranking-item">
                        <span class="rank">{i}</span>
                        <span class="entity-name">{_e(n)}</span>
                        <div class="bar-container">
                            <div class="bar" style="width: {int(c / mx * 100)}%"></div>
                        </div>
                        <span class="bar-count">{c} 条</span>
                    </div>""" for i, (n, c) in enumerate(top, 1))
    return f"""
            <div class="ranking-section">
                <div class="ranking-title">{title}</div>
                <div class="ranking-list">{rows}
                </div>
            </div>"""


# ---------------------------------------------------------------------------
# 新增板块 1：每日要点总结
# ---------------------------------------------------------------------------

def _summary_section(summary_data: Dict[str, Any]) -> str:
    """渲染每日要点总结板块。"""
    if not summary_data or not summary_data.get("boards"):
        return ""

    boards = summary_data["boards"]
    date = summary_data.get("date", "")

    cards = []
    for board_name, text in boards.items():
        cards.append(f"""
            <div class="summary-card">
                <div class="summary-card-title">{_e(board_name)}</div>
                <div class="summary-card-text">{_e(text)}</div>
            </div>""")

    return f"""
    <div class="dashboard-section">
        <h2 class="section-title">📝 每日要点总结（{_e(date)}）</h2>
        <div class="summary-grid">{''.join(cards)}
        </div>
    </div>"""


# ---------------------------------------------------------------------------
# 新增板块 2：热度看板
# ---------------------------------------------------------------------------

def _heat_section(heat_data: Dict[str, Any]) -> str:
    """渲染热度看板板块。"""
    if not heat_data or not heat_data.get("entities"):
        return ""

    entities = heat_data["entities"]
    date = heat_data.get("date", "")

    # 只显示有新闻的机构
    active = [e for e in entities if e["news_count"] > 0]
    if not active:
        return f"""
    <div class="dashboard-section">
        <h2 class="section-title">🔥 今日搜索热度（{_e(date)}）</h2>
        <div class="empty-state"><div class="icon">📭</div><div>今日暂无机构动态</div></div>
    </div>"""

    rows = []
    for e in active:
        heat = e.get("heat_level", "—")
        note = e.get("heat_note", "")
        name = e["name"]
        country = e.get("country", "")
        count = e["news_count"]
        rows.append(f"""
            <div class="heat-item">
                <span class="heat-level">{heat}</span>
                <span class="heat-entity">{_e(name)}</span>
                <span class="heat-country">{_e(country)}</span>
                <span class="heat-count">{count} 条</span>
                <span class="heat-note">{_e(note)}</span>
            </div>""")

    return f"""
    <div class="dashboard-section">
        <h2 class="section-title">🔥 今日搜索热度（{_e(date)}）</h2>
        <div class="heat-list">{''.join(rows)}
        </div>
    </div>"""


# ---------------------------------------------------------------------------
# 新增板块 3：新闻表格视图
# ---------------------------------------------------------------------------

def _table_section(items: List[Dict[str, Any]], emap: Dict[str, Any],
                   now: datetime, max_rows: int = 100) -> str:
    """渲染新闻表格视图。"""
    today_midnight = now.astimezone(CST).replace(hour=0, minute=0, second=0, microsecond=0)

    # 取今日新闻
    today_items = []
    for it in items:
        pa = it.get("published_at")
        if not pa:
            continue
        try:
            dt = datetime.fromisoformat(pa).astimezone(CST)
            if dt >= today_midnight:
                today_items.append((dt, it))
        except Exception:
            continue

    today_items.sort(key=lambda x: x[0], reverse=True)
    today_items = today_items[:max_rows]

    if not today_items:
        return """
    <div class="dashboard-section">
        <h2 class="section-title">📋 新闻详情表</h2>
        <div class="empty-state"><div class="icon">📭</div><div>今日暂无新闻</div></div>
    </div>"""

    rows_html = []
    for dt, it in today_items:
        date_str = dt.strftime("%Y-%m-%d %H:%M")
        evt_type = it.get("event_type", "")
        entity = it.get("matched_entity") or "行业动态"
        # 事件要点 = 中文标题 + 中文摘要
        key_point = it.get("title_zh") or it.get("title", "")
        summary = it.get("summary_zh", "")
        if summary:
            key_point = f"{key_point}（{summary}）"
        # 分析判断 = 模型判断理由
        analysis = it.get("_model_reason", "")
        # 来源 = 域名
        from urllib.parse import urlparse
        domain = ""
        try:
            domain = urlparse(it.get("url", "")).netloc.replace("www.", "")
        except Exception:
            pass
        url = it.get("url", "")
        # 原文标题作为来源名称
        source_name = it.get("title", "")[:50]
        rows_html.append(f"""
            <tr>
                <td>{_e(date_str)}</td>
                <td>{_e(evt_type)}</td>
                <td>{_e(entity)}</td>
                <td>{_e(key_point)}</td>
                <td>{_e(analysis)}</td>
                <td>{_e(domain)}</td>
                <td><a href="{_e(url)}" target="_blank">{_e(source_name)}</a></td>
            </tr>""")

    return f"""
    <div class="dashboard-section">
        <h2 class="section-title">📋 新闻详情表（今日 {len(today_items)} 条）</h2>
        <div class="table-wrapper">
            <table class="news-table">
                <thead>
                    <tr>
                        <th>日期</th>
                        <th>事件类型</th>
                        <th>集团</th>
                        <th>事件要点</th>
                        <th>分析判断</th>
                        <th>来源</th>
                        <th>链接</th>
                    </tr>
                </thead>
                <tbody>{''.join(rows_html)}
                </tbody>
            </table>
        </div>
    </div>"""


# ---------------------------------------------------------------------------
# 主渲染函数
# ---------------------------------------------------------------------------

def render(items: List[Dict[str, Any]], sources: Dict[str, Any],
           now: datetime = None,
           summary_data: Dict[str, Any] = None,
           heat_data: Dict[str, Any] = None) -> str:
    now = now or datetime.now(UTC)
    boards = sources["boards"]
    emap = {e["name"]: e for e in sources["entities"]}
    items = [i for i in items if i.get("published_at")]

    cst_now = now.astimezone(CST)
    today_midnight = cst_now.replace(hour=0, minute=0, second=0, microsecond=0)
    cutoffs = {k: today_midnight - timedelta(days=d - 1) for k, _, d in TABS}
    buckets = {k: [i for i in items
                   if datetime.fromisoformat(i["published_at"]).astimezone(CST) >= cutoffs[k]]
               for k, _, _ in TABS}
    for v in buckets.values():
        v.sort(key=lambda i: i["published_at"], reverse=True)

    rank_titles = {"today": "📈 今日机构动态排行", "last3days": "📈 近3天机构动态排行",
                   "lastweek": "📈 近1周机构动态排行"}
    labels = {"today": "今日动态", "last3days": "近3天动态", "lastweek": "近1周动态"}

    loc_counts = {}
    for k in buckets:
        c = defaultdict(int)
        for it in buckets[k]:
            c[_board_of(it, emap, "其他")] += 1
        loc_counts[k] = {b["name"]: c.get(b["name"], 0) for b in boards}

    css = (TPL_DIR / "style.css").read_text(encoding="utf-8")
    js = (TPL_DIR / "app.js").read_text(encoding="utf-8")

    stats_js = ",\n            ".join(
        f"{k}: {{ label: '{labels[k]}', value: '{len(buckets[k])} 条新闻' }}" for k in buckets)
    loc_js = ",\n            ".join(f"{k}: {_j.dumps(v, ensure_ascii=False)}" for k, v in loc_counts.items())

    tab_btns = "".join(f"""
        <button class="tab-btn{' active' if i == 0 else ''}" onclick="showTab('{k}', this)">
            {lbl} <span class="count">{len(buckets[k])}</span>
        </button>""" for i, (k, lbl, _) in enumerate(TABS))

    map_tabs = "".join(f"""
            <button class="map-tab{' active' if i == 0 else ''}" onclick="selectMapTime('{k}', this)">
                {lbl} <span class="count">{len(buckets[k])}</span>
            </button>""" for i, (k, lbl, _) in enumerate(TABS))

    cards = "".join(f"""
            <div class="region-card {'has-news' if loc_counts['today'][b['name']] else 'no-news'}" data-location="{_e(b['name'])}" onclick="filterByLocation('{_e(b['name'])}')">
                <div class="region-flag">{b['flag']}</div>
                <div class="region-name">{_e(b['name'])}</div>
                <div class="region-count"><span class="count-num">{loc_counts['today'][b['name']]}</span> 条动态</div>
            </div>""" for b in boards)

    contents = "".join(f"""
    <div id="tab-{k}" class="tab-content{' active' if i == 0 else ''}">
{_groups(buckets[k], boards, emap, now)}
    </div>""" for i, (k, _, _) in enumerate(TABS))

    hidden = "".join(f"""
        <div id="ranking-{k}-data" style="display:none;">{_ranking(buckets[k], rank_titles[k])}
        </div>""" for k in buckets)

    # 新增板块
    summary_html = _summary_section(summary_data)
    heat_html = _heat_section(heat_data)
    table_html = _table_section(items, emap, now)

    # 视图切换：列表 / 地图 / 表格
    view_toggle = """
    <div class="view-toggle">
        <button class="view-btn active" onclick="switchView('list', this)">📋 列表视图</button>
        <button class="view-btn" onclick="switchView('map', this)">🗺️ 地图视图</button>
        <button class="view-btn" onclick="switchView('table', this)">📊 表格视图</button>
    </div>"""

    # 表格视图内容（独立 div）
    table_view = f"""
    <div id="table-view" class="tab-content" style="display:none;">
{table_html}
    </div>"""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>海外医疗集团动态分析看板</title>
    <style>
{css}
        /* 二代新增样式 */
        .dashboard-section {{
            background: rgba(255,255,255,0.95);
            padding: 22px 28px;
            border-radius: 12px;
            margin-bottom: 25px;
            box-shadow: 0 4px 20px rgba(0,0,0,0.1);
            border-left: 5px solid #003B83;
        }}
        .section-title {{
            color: #003B83;
            font-size: 18px;
            font-weight: 700;
            margin-bottom: 16px;
        }}
        /* 要点总结卡片 */
        .summary-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
            gap: 16px;
        }}
        .summary-card {{
            background: #f0f7ff;
            border-radius: 10px;
            padding: 16px;
            border: 1px solid #d0e3ff;
        }}
        .summary-card-title {{
            color: #003B83;
            font-size: 15px;
            font-weight: 600;
            margin-bottom: 8px;
        }}
        .summary-card-text {{
            color: #333;
            font-size: 14px;
            line-height: 1.6;
        }}
        /* 热度看板 */
        .heat-list {{
            display: flex;
            flex-direction: column;
            gap: 8px;
        }}
        .heat-item {{
            display: flex;
            align-items: center;
            gap: 12px;
            padding: 10px 14px;
            background: #f0f7ff;
            border-radius: 8px;
            border: 1px solid #d0e3ff;
        }}
        .heat-level {{
            font-size: 18px;
            min-width: 60px;
        }}
        .heat-entity {{
            color: #003B83;
            font-weight: 600;
            font-size: 14px;
            min-width: 180px;
        }}
        .heat-country {{
            color: #666;
            font-size: 13px;
            min-width: 80px;
        }}
        .heat-count {{
            color: #0052B8;
            font-size: 13px;
            font-weight: 600;
            min-width: 50px;
        }}
        .heat-note {{
            color: #555;
            font-size: 13px;
        }}
        /* 新闻表格 */
        .table-wrapper {{
            overflow-x: auto;
        }}
        .news-table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 13px;
        }}
        .news-table th {{
            background: #003B83;
            color: white;
            padding: 10px 12px;
            text-align: left;
            position: sticky;
            top: 0;
            white-space: nowrap;
        }}
        .news-table td {{
            padding: 8px 12px;
            border-bottom: 1px solid #e3f2fd;
            vertical-align: top;
        }}
        .news-table tr:nth-child(even) {{
            background: #f8fbff;
        }}
        .news-table tr:hover {{
            background: #e3f2fd;
        }}
        .news-table a {{
            color: #0052B8;
            text-decoration: none;
        }}
        .news-table a:hover {{
            text-decoration: underline;
        }}
    </style>
</head>
<body>
    <h1>🏥 海外医疗集团动态分析看板</h1>
    <div class="summary">
        <div class="summary-title">📊 数据概览</div>
        <div class="summary-stats">
            <div class="stat-item">
                <span class="stat-label">更新时间</span>
                <span class="stat-value">{now.astimezone(CST).strftime('%Y年%m月%d日 %H:%M')}</span>
            </div>
            <div class="stat-item">
                <span class="stat-label">监测范围</span>
                <span class="stat-value">{len(sources['entities'])} 家机构</span>
            </div>
            <div class="stat-item" id="stat-active">
                <span class="stat-label" id="stat-label">今日动态</span>
                <span class="stat-value" id="stat-value">{len(buckets['today'])} 条新闻</span>
            </div>
        </div>

        <div id="ranking-container">{_ranking(buckets['today'], rank_titles['today'])}
        </div>
{hidden}
    </div>

    <!-- 二代新增：每日要点总结 -->
{summary_html}

    <!-- 二代新增：热度看板 -->
{heat_html}

{view_toggle}

    <div id="map-view" class="map-container">
        <div class="map-title">🌏 选择国家/地区查看动态</div>
        <div class="map-tabs">{map_tabs}
        </div>
        <div class="region-grid" id="region-grid">{cards}
        </div>
    </div>

    <div id="country-filter" class="country-filter">
        <span id="filter-name"></span>
        <button onclick="clearFilter()">✕ 清除筛选</button>
    </div>

    <div class="tabs">{tab_btns}
    </div>
{contents}

    <!-- 二代新增：表格视图 -->
{table_view}

    <script>
        const statsData = {{
            {stats_js}
        }};
        const locationCounts = {{
            {loc_js}
        }};
{js}

        // 二代新增：表格视图切换
        function switchView(view, btn) {{
            document.querySelectorAll('.view-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');

            const listView = document.querySelector('.tabs').parentElement.querySelector('.tab-content');
            const mapView = document.getElementById('map-view');
            const tableView = document.getElementById('table-view');

            // 隐藏所有 tab-content
            document.querySelectorAll('[id^="tab-"]').forEach(el => {{
                if (view !== 'table') {{
                    el.style.display = el.classList.contains('active') ? 'block' : 'none';
                }} else {{
                    el.style.display = 'none';
                }}
            }});

            if (view === 'list') {{
                mapView.style.display = 'none';
                tableView.style.display = 'none';
                document.querySelector('.tabs').style.display = 'flex';
                document.querySelector('[id^="tab-"].active').style.display = 'block';
            }} else if (view === 'map') {{
                mapView.style.display = 'block';
                tableView.style.display = 'none';
                document.querySelector('.tabs').style.display = 'flex';
            }} else if (view === 'table') {{
                mapView.style.display = 'none';
                tableView.style.display = 'block';
                document.querySelector('.tabs').style.display = 'none';
            }}
        }}
    </script>
</body>
</html>"""


def write(items: List[Dict[str, Any]], sources: Dict[str, Any], out_path: Path,
          summary_data: Dict[str, Any] = None,
          heat_data: Dict[str, Any] = None) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    h = render(items, sources, summary_data=summary_data, heat_data=heat_data)
    out_path.write_text(h, encoding="utf-8")
    return len(h)
