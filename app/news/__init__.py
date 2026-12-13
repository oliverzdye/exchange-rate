"""新浪财经汇率新闻采集与信号抽取模块。

子模块：
- crawler：抓取（crawlee 主路径 + requests 兜底）
- signals：关键词规则抽取（情绪/影响/期限/分类）
- service：编排、入库、情绪聚合、健康状态
"""
