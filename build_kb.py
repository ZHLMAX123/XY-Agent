#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 CSV 构建本地知识库(ChromaDB 向量库)。

CSV 列(表头)：intent_l1, intent_l2, question, answer
用法：
    python build_kb.py [csv路径]
不传路径时默认读 knowledge_base.example.csv。
构建结果写入 src/data/chroma_db/（已被 .gitignore 排除）。
首次运行会自动下载 BGE-large-zh-v1.5 中文 embedding 模型(约 1.3GB)。
"""
import sys
import csv
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / 'src'))
from services.knowledge_base import KnowledgeBase


def main():
    csv_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / 'knowledge_base.example.csv'
    if not csv_path.exists():
        print(f"❌ CSV 不存在: {csv_path}")
        sys.exit(1)

    scripts = []
    with open(csv_path, encoding='utf-8') as f:
        for i, row in enumerate(csv.DictReader(f)):
            q = (row.get('question') or '').strip()
            if not q:
                continue
            scripts.append({
                'id': i + 1,
                'user_question': q,
                'intent_l1': (row.get('intent_l1') or '').strip(),
                'intent_l2': (row.get('intent_l2') or '').strip(),
                'answer': (row.get('answer') or '').strip(),
            })

    print(f"读取 {len(scripts)} 条话术，开始构建向量库...")
    kb = KnowledgeBase()
    kb.add_scripts(scripts)
    print(f"✅ 完成，知识库现有 {kb.count()} 条话术")


if __name__ == '__main__':
    main()
