# 海外医疗集团动态分析看板

在初代「海外医疗集团动态监测」基础上新增三大功能：

1. **每日要点总结** — 按国家/集团切分，LLM 生成 2-3 句要点
2. **搜索热度看板** — 每家医疗集团当日新闻热度等级（🔥🔥🔥/🔥🔥/🔥/—）
3. **新闻详情表格** — 列：日期、事件类型、集团、事件要点、分析判断、来源、链接

## 网站地址

https://fhstrategy.github.io/oversea-healthcare-dashboard/

## 架构

```
抓取 (Firecrawl) → 规范化 → 去重 → 实体匹配 → 筛选 → 富化 (DashScope)
  → 7天窗口合并 → 每日要点总结 → 热度看板 → 网页生成 → GitHub Pages
  → 飞书底稿 (append-only)
  → 审计日志 (data/audit/*.jsonl)
```

## 配置文件

- `config/sources.yaml` — 监测目标（26 家机构）、板块、行业源
- `config/filters.yaml` — 筛选规则、事件类型分类、模型精筛配置

## GitHub Secrets

| Secret | 用途 |
|--------|------|
| `FIRECRAWL_API_KEY` | Firecrawl 搜索 API |
| `DASHSCOPE_API_KEY` | 阿里云百炼 LLM |
| `FEISHU_APP_ID` | 飞书应用 |
| `FEISHU_APP_SECRET` | 飞书应用密钥 |
| `FEISHU_BASE_TOKEN` | 飞书多维表格 |
| `FEISHU_TABLE_ID` | 飞书表 ID |
