"""旧产品工具同样使用员工及用户的有效授权。"""
from langchain.tools import tool

from app import knowledge


def make_wiki_tools(employee_id: str, user_id: str | None):
    @tool
    def query_product_wiki(category: str = "", keyword: str = "") -> str:
        """按分类和关键词检索产品资料、解决方案或行业案例。"""
        query = f"{category} {keyword}".strip()
        if not query:
            return "请提供搜索关键词或分类。"
        return knowledge.search(query, employee_id, user_id, top_k=5)

    @tool
    def list_product_catalog() -> str:
        """检索自研产品目录及各产品线简要说明。"""
        return knowledge.search("自研产品目录 产品线 完整目录 简要说明", employee_id, user_id, top_k=5)

    return {t.name: t for t in (query_product_wiki, list_product_catalog)}
