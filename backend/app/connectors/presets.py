"""MCP 连接器预置目录：管理员可一键添加的常见 MCP 服务。

数据来源：OpenWork external-mcp-presets.ts 的公开服务信息（MCP 端点地址、
OAuth 认证类型、描述——纯公开事实，非 EE License 下的代码逻辑），
已补充整合为 UniEmployee 格式的配置结构。
"""

from __future__ import annotations

CONNECTOR_PRESETS: list[dict] = [
    {
        "id": "github",
        "name": "GitHub",
        "description": "仓库、Issue、PR 和 CI 查询。需要管理员预先注册 GitHub OAuth App。",
        "config": {
            "transport": "http",
            "url": "https://api.githubcopilot.com/mcp/",
            "auth_type": "oauth2",
            "oauth_issuer": "https://github.com/login/oauth",
            "oauth_resource": "https://api.githubcopilot.com/mcp/",
            "oauth_scopes": "repo read:org read:user",
            "oauth_client_required": True,
        },
    },
    {
        "id": "notion",
        "name": "Notion",
        "description": "页面、数据库和项目文档同步。",
        "config": {
            "transport": "http",
            "url": "https://mcp.notion.com/mcp",
            "auth_type": "oauth2",
        },
    },
    {
        "id": "linear",
        "name": "Linear",
        "description": "Sprint 规划和工单管理。",
        "config": {
            "transport": "http",
            "url": "https://mcp.linear.app/mcp",
            "auth_type": "oauth2",
        },
    },
    {
        "id": "slack",
        "name": "Slack",
        "description": "频道消息、私信和搜索。需要管理员预先注册 Slack OAuth App。",
        "config": {
            "transport": "http",
            "url": "https://mcp.slack.com/mcp",
            "auth_type": "oauth2",
            "oauth_issuer": "https://mcp.slack.com",
            "oauth_client_required": True,
            "oauth_scopes": "search:read.public search:read.private chat:write channels:history users:read",
        },
    },
    {
        "id": "stripe",
        "name": "Stripe",
        "description": "支付、发票和订阅查询。",
        "config": {
            "transport": "http",
            "url": "https://mcp.stripe.com",
            "auth_type": "oauth2",
        },
    },
    {
        "id": "sentry",
        "name": "Sentry",
        "description": "发布追踪和生产错误定位。",
        "config": {
            "transport": "http",
            "url": "https://mcp.sentry.dev/mcp",
            "auth_type": "oauth2",
        },
    },
    {
        "id": "figma",
        "name": "Figma",
        "description": "读取 Figma 文件、设计稿和开发模式详情。",
        "config": {
            "transport": "http",
            "url": "https://mcp.figma.com/mcp",
            "auth_type": "oauth2",
        },
    },
    {
        "id": "airtable",
        "name": "Airtable",
        "description": "读取和更新 Airtable 表格、数据库和记录。",
        "config": {
            "transport": "http",
            "url": "https://mcp.airtable.com/mcp",
            "auth_type": "oauth2",
        },
    },
    {
        "id": "vercel",
        "name": "Vercel",
        "description": "管理 Vercel 项目、部署和日志。",
        "config": {
            "transport": "http",
            "url": "https://mcp.vercel.com",
            "auth_type": "oauth2",
        },
    },
    {
        "id": "render",
        "name": "Render",
        "description": "部署和管理 Render 服务、数据库和日志。",
        "config": {
            "transport": "http",
            "url": "https://mcp.render.com/mcp",
            "auth_type": "oauth2",
        },
    },
    {
        "id": "monday",
        "name": "monday.com",
        "description": "管理 monday.com 看板、条目和工作区。",
        "config": {
            "transport": "http",
            "url": "https://mcp.monday.com/mcp",
            "auth_type": "oauth2",
        },
    },
    {
        "id": "posthog",
        "name": "PostHog",
        "description": "查询 PostHog 事件、用户和数据分析洞察。",
        "config": {
            "transport": "http",
            "url": "https://mcp.posthog.com/mcp",
            "auth_type": "oauth2",
        },
    },
    {
        "id": "grafana",
        "name": "Grafana Cloud",
        "description": "查询指标、日志、追踪，查看仪表盘和告警。",
        "config": {
            "transport": "http",
            "url": "https://mcp.grafana.com/mcp",
            "auth_type": "oauth2",
        },
    },
    {
        "id": "context7",
        "name": "Context7",
        "description": "最新库文档和代码示例。无需 API Key，支持匿名访问（有速率限制）。",
        "config": {
            "transport": "http",
            "url": "https://mcp.context7.com/mcp",
        },
    },
    {
        "id": "healthvietnam",
        "name": "Health Vietnam",
        "description": "开源双语医学指南、ICD-10 查询与 WHO 亚太临床计算器（仅公开只读参考，勿传个人健康隐私）。",
        "config": {
            "transport": "http",
            "url": "https://healthvietnam.com/mcp",
        },
    },
    {
        "id": "huggingface",
        "name": "Hugging Face",
        "description": "浏览 HuggingFace 模型、数据集和 Spaces。",
        "config": {
            "transport": "http",
            "url": "https://huggingface.co/mcp",
            "auth_type": "oauth2",
        },
    },
    {
        "id": "cal",
        "name": "Cal.com",
        "description": "管理 Cal.com 日程、活动类型和预订。",
        "config": {
            "transport": "http",
            "url": "https://mcp.cal.com/mcp",
            "auth_type": "oauth2",
        },
    },
    {
        "id": "canva",
        "name": "Canva",
        "description": "搜索和创建 Canva 设计、文件夹和素材。",
        "config": {
            "transport": "http",
            "url": "https://mcp.canva.com/mcp",
            "auth_type": "oauth2",
        },
    },
    {
        "id": "polar",
        "name": "Polar",
        "description": "产品、订阅、订单和客户账单管理。",
        "config": {
            "transport": "http",
            "url": "https://mcp.polar.sh/mcp/polar-mcp",
            "auth_type": "oauth2",
        },
    },
    {
        "id": "granola",
        "name": "Granola",
        "description": "搜索会议笔记和转录内容。",
        "config": {
            "transport": "http",
            "url": "https://mcp.granola.ai/mcp",
            "auth_type": "oauth2",
        },
    },
]

# preset_id → preset，用于快速查找
PRESET_MAP: dict[str, dict] = {p["id"]: p for p in CONNECTOR_PRESETS}
