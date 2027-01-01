"""从已验证的 OIDC 声明提取可用于企业目录匹配的字段。"""

import re


def employee_number(claims):
    value = claims.get("employee_number")
    return str(value).strip() if type(value) in (str, int) else ""


def verified_phone(claims):
    value = claims.get("phone_number")
    if claims.get("phone_number_verified") is True and isinstance(value, str):
        value = value.strip()
        if re.fullmatch(r"\+[1-9][0-9]{7,14}", value):
            return value
    return ""
