"""docx 产出：把库里的事实/配方直接印成与工作台一致的文档。

三块分工：
  naming  英文名规范化、文件名与页眉编码（PCT-…-KH / Code：…）
  cells   逐格写入的原语（只换文字，字体/字号/行高/底纹全部保留）
  pct     产品成分分析表（PCT）客户版/海关版

模板文件放在 qa_docs/static/docx/ 下，与工作台 config/forms 里那两份是同一批字节；
数据库里 qa.doc.template 挂了附件的优先用附件（模板改版走模板记录，不改代码）。
"""

from . import cells, naming, pct  # noqa: F401
