"""将已注册的经营分析连接器绑定到小数，保留现有员工配置。"""

import json
import time
from contextlib import closing

from app import catalog
from app.connectors import business_analysis as ba

GUIDANCE = """

## 经营分析连接器
当用户询问经营分析、三清单或智联制造时，先调用 business_analysis_access_status 检查账号。随后通过经营分析 MCP 查询 list_modules，按已授权模块调用 scope、summary 或 customers。summary 生成看板时原样展示返回的报告链接。未指定模板且无默认值时询问用户本次选择，再用 template 参数重试。智联制造为模拟数据。不同模块口径独立，缺失数据须说明。
"""


def main():
    config = {"transport": "http", "url": ba.endpoint(), "auth_type": ba.MODE,
              "tool_policy": {"mode": "read_only"}}
    ba.validate(config)
    with closing(catalog._conn()) as db:
        employee = db.execute("SELECT persona FROM employees WHERE id=? AND deleted_at IS NULL",
                              (ba.EMPLOYEE_ID,)).fetchone()
        if not employee:
            raise SystemExit("数据分析专家不存在。")
        existing = db.execute("SELECT config,deleted_at FROM connectors WHERE id=?",
                              (ba.CONNECTOR_ID,)).fetchone()
        if existing:
            if existing["deleted_at"] or json.loads(existing["config"]) != config:
                raise SystemExit("连接器已存在且配置不同，请先人工核对。")
        else:
            db.execute("INSERT INTO connectors(id,name,description,config) VALUES(?,?,?,?)",
                       (ba.CONNECTOR_ID, "经营分析", "三清单与智联制造经营分析，按当前用户匹配业务权限",
                        json.dumps(config, ensure_ascii=False)))
        db.execute("INSERT INTO employee_connectors(employee_id,connector_id) VALUES(?,?) "
                   "ON CONFLICT DO NOTHING", (ba.EMPLOYEE_ID, ba.CONNECTOR_ID))
        persona = employee["persona"] or ""
        if "## 经营分析连接器" not in persona:
            db.execute("UPDATE employees SET persona=?,updated_at=? WHERE id=?",
                       (persona + GUIDANCE, time.strftime("%Y-%m-%d %H:%M:%S"), ba.EMPLOYEE_ID))
        db.commit()
    print("经营分析已绑定数据分析专家。")


if __name__ == "__main__":
    main()
