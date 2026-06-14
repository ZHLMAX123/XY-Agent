"""
商品去重模块

提供 URL 级别去重和文案语义去重（bigram Jaccard 相似度），
不依赖外部 embedding 模型。
"""

import json
import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

DEFAULT_RECORDS_PATH = "data/published_records.json"


class ProductDedup:
    """商品去重检测器"""

    def __init__(self, records_path: Optional[str] = None):
        """
        Args:
            records_path: 已发布记录 JSON 文件路径
                         默认: data/published_records.json
        """
        self._records_path = Path(records_path or DEFAULT_RECORDS_PATH)
        self._lock = threading.Lock()
        self._records: List[Dict] = self._load_records()

    # ==================== 内部加载/保存 ====================

    def _load_records(self) -> List[Dict]:
        """从 JSON 文件加载已发布商品记录"""
        try:
            if self._records_path.exists():
                with open(self._records_path, "r", encoding="utf-8") as f:
                    records = json.load(f)
                logger.info(f"已加载 {len(records)} 条发布记录 ({self._records_path})")
                return records
            else:
                self._records_path.parent.mkdir(parents=True, exist_ok=True)
                with open(self._records_path, "w", encoding="utf-8") as f:
                    json.dump([], f, ensure_ascii=False, indent=2)
                logger.info(f"已初始化空发布记录文件: {self._records_path}")
                return []
        except Exception as e:
            logger.warning(f"加载发布记录失败，将使用空记录: {e}")
            return []

    def _persist_records(self) -> None:
        """将内存中的记录持久化到 JSON 文件（调用方须持有锁）"""
        try:
            with open(self._records_path, "w", encoding="utf-8") as f:
                json.dump(self._records, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"保存发布记录失败: {e}")
            raise

    # ==================== 公开接口 ====================

    def is_url_published(self, url: str) -> bool:
        """URL 级别去重

        Args:
            url: 商品 URL

        Returns:
            True 表示该 URL 已发布过
        """
        with self._lock:
            for record in self._records:
                if record.get("url") == url:
                    logger.debug(f"URL 已发布过: {url}")
                    return True
            return False

    def is_text_similar(
        self, new_text: str, threshold: float = 0.85
    ) -> Dict:
        """文案语义去重 — 与已发布的所有文案做相似度对比

        使用字符级 bigram Jaccard 相似度，不依赖 embedding 模型。

        Args:
            new_text: 待检测文案（title + description 拼接后传入）
            threshold: 相似度阈值，超过则判定为重复，默认 0.85

        Returns:
            {
                "is_similar": bool,
                "most_similar_text": str,   # 最相似的已发布文案
                "similarity": float,        # 与最相似文案的相似度分数
            }
        """
        with self._lock:
            best_score = 0.0
            best_text = ""

            for record in self._records:
                existing_text = (
                    record.get("title", "") + " " + record.get("description", "")
                ).strip()
                if not existing_text:
                    continue

                score = self._jaccard_similarity(new_text, existing_text)
                if score > best_score:
                    best_score = score
                    best_text = existing_text

            is_similar = best_score >= threshold
            if is_similar:
                logger.info(
                    f"文案相似度过高 ({best_score:.3f} >= {threshold}): {new_text[:30]}..."
                )

            return {
                "is_similar": is_similar,
                "most_similar_text": best_text,
                "similarity": best_score,
            }

    def save_published(
        self, url: str, title: str, description: str = ""
    ) -> None:
        """保存已发布记录

        Args:
            url: 商品 URL
            title: 商品标题
            description: 商品描述（可选）
        """
        record: Dict = {
            "url": url,
            "title": title,
            "description": description,
            "published_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

        with self._lock:
            self._records.append(record)
            self._persist_records()

        logger.info(f"已保存发布记录: {title} ({url})")

    # ==================== 算法工具 ====================

    def _jaccard_similarity(self, text1: str, text2: str) -> float:
        """字符级 bigram Jaccard 相似度

        将每段文本拆分成所有连续 2-gram 字符对，
        计算交集/并集，范围 [0, 1]。

        Args:
            text1: 第一段文本
            text2: 第二段文本

        Returns:
            Jaccard 相似度，0.0 表示完全不同，1.0 表示完全相同
        """
        def bigrams(text: str):
            return {text[i: i + 2] for i in range(len(text) - 1)}

        set1 = bigrams(text1)
        set2 = bigrams(text2)

        if not set1 and not set2:
            return 1.0
        if not set1 or not set2:
            return 0.0

        intersection = set1 & set2
        union = set1 | set2
        return len(intersection) / len(union)
