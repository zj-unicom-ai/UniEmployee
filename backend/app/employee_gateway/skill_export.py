"""专属桌面 Skill 只包含公开信息和远程调用说明。"""
import hashlib
import io
import json
import re
import zipfile

import yaml


def build_skill(employee_id: str, name: str, description: str) -> tuple[str, bytes]:
    suffix = re.sub("[^a-z0-9]+", "-", employee_id.lower()).strip("-")[:50].rstrip("-")
    if not suffix or suffix != employee_id:
        digest = hashlib.sha256(employee_id.encode()).hexdigest()[:10]
        suffix = (suffix[:38].rstrip("-") + "-" + digest).lstrip("-")
    slug = "uniemployee-" + suffix
    summary = " ".join(f"用户指定调用 UniEmployee 的{name}时使用。{description}".split())[:800]
    header = yaml.safe_dump({"name": slug, "description": summary}, allow_unicode=True, width=1000)
    employee = json.dumps(employee_id, ensure_ascii=False).replace("`", "\\u0060")
    content = f"""---
{header}---

# 调用 UniEmployee 数字员工

通过已配置的 UniEmployee MCP 服务执行任务。员工 ID 固定为 `{employee}`。
首次调用前用 `get_employee` 核对该 ID 和权限。目标不可用时告知用户，不切换员工。
令牌只保存在桌面客户端的 MCP 配置中。

- 使用 `invoke_employee`，传入上述 `employee_id` 和用户的 `message`。同一任务追问时复用返回的 `conversation_id`。如指定技能，从员工详情选择 `skills[].name` 传给 `pinned_skills`。
- 保存 `run_id`。遇到 `queued` 或 `running`，用 `get_employee_run` 查询。遇到 `active_run`，新消息尚未提交，先查已有任务。不要重复提交。
- 遇到 `interrupted`，请用户在 UniEmployee 的「MCP 网关」核对和处理审批。处理后查询原任务，再用 `resumed_run_id` 查询续跑结果。不得代替用户审批。
- 遇到 `done` 时转述 `answer` 并保留来源。用户要求停止时使用 `cancel_employee_run` 并查询最终状态。其他异常请告知用户，不自动重试有副作用的操作。
"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"{slug}/SKILL.md", content)
    return slug + ".zip", buffer.getvalue()
