#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""性能监控服务 - 记录统计回复耗时"""

import time
import json
import logging
from datetime import datetime, date
from pathlib import Path
from typing import Dict, List, Optional
from dataclasses import dataclass, asdict
from collections import defaultdict

logger = logging.getLogger(__name__)


@dataclass
class ReplyMetric:
    timestamp: str
    contact_name: str
    message_length: int
    reply_length: int
    ai_generation_time: float
    total_reply_time: float
    intent: Optional[str] = None
    provider: Optional[str] = None


class PerformanceMonitor:
    """性能监控服务"""

    def __init__(self, data_dir: Optional[Path] = None):
        self.data_dir = data_dir or Path("./data")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.metrics_file = self.data_dir / "performance_metrics.json"
        
        self._current_operation: Optional[Dict] = None
        self._metrics: List[ReplyMetric] = []
        self._daily_stats: Dict[str, Dict] = defaultdict(lambda: {
            'total_replies': 0,
            'total_time': 0.0,
            'total_ai_time': 0.0,
            'min_time': float('inf'),
            'max_time': 0.0
        })
        
        self._load_metrics()

    def _load_metrics(self):
        """加载历史指标"""
        if self.metrics_file.exists():
            try:
                with open(self.metrics_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self._metrics = [ReplyMetric(**m) for m in data.get('metrics', [])]
                    self._rebuild_daily_stats()
            except Exception as e:
                logger.warning(f"加载性能指标失败: {e}")

    def _save_metrics(self):
        """保存指标到文件"""
        try:
            data = {
                'metrics': [asdict(m) for m in self._metrics[-1000:]],
                'updated_at': datetime.now().isoformat()
            }
            with open(self.metrics_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.warning(f"保存性能指标失败: {e}")

    def _rebuild_daily_stats(self):
        """重建每日统计"""
        self._daily_stats.clear()
        for metric in self._metrics:
            day = metric.timestamp[:10]
            self._update_daily_stats(day, metric.total_reply_time, metric.ai_generation_time)

    def _update_daily_stats(self, day: str, total_time: float, ai_time: float):
        """更新每日统计"""
        stats = self._daily_stats[day]
        stats['total_replies'] += 1
        stats['total_time'] += total_time
        stats['total_ai_time'] += ai_time
        stats['min_time'] = min(stats['min_time'], total_time)
        stats['max_time'] = max(stats['max_time'], total_time)

    def start_reply_timer(self, contact_name: str, message: str):
        """开始计时"""
        self._current_operation = {
            'start_time': time.time(),
            'contact_name': contact_name,
            'message': message,
            'message_length': len(message),
            'ai_start_time': None,
            'ai_end_time': None
        }

    def mark_ai_start(self):
        """标记AI生成开始"""
        if self._current_operation:
            self._current_operation['ai_start_time'] = time.time()

    def mark_ai_end(self):
        """标记AI生成结束"""
        if self._current_operation:
            self._current_operation['ai_end_time'] = time.time()

    def end_reply_timer(self, reply: str, intent: Optional[str] = None, 
                        provider: Optional[str] = None) -> Optional[ReplyMetric]:
        """结束计时并记录指标"""
        if not self._current_operation:
            return None

        end_time = time.time()
        op = self._current_operation
        
        total_time = end_time - op['start_time']
        ai_time = 0.0
        if op.get('ai_start_time') and op.get('ai_end_time'):
            ai_time = op['ai_end_time'] - op['ai_start_time']

        metric = ReplyMetric(
            timestamp=datetime.now().isoformat(),
            contact_name=op['contact_name'],
            message_length=op['message_length'],
            reply_length=len(reply),
            ai_generation_time=round(ai_time, 3),
            total_reply_time=round(total_time, 3),
            intent=intent,
            provider=provider
        )

        self._metrics.append(metric)
        self._update_daily_stats(date.today().isoformat(), total_time, ai_time)
        self._current_operation = None
        
        self._save_metrics()
        
        logger.info(f"回复耗时: {total_time:.2f}s (AI: {ai_time:.2f}s)")
        
        return metric

    def get_average_reply_time(self, days: int = 7) -> float:
        """获取平均回复时长"""
        if not self._metrics:
            return 0.0
        
        cutoff = datetime.now().timestamp() - (days * 24 * 3600)
        recent_metrics = [
            m for m in self._metrics 
            if datetime.fromisoformat(m.timestamp).timestamp() > cutoff
        ]
        
        if not recent_metrics:
            return 0.0
        
        return sum(m.total_reply_time for m in recent_metrics) / len(recent_metrics)

    def get_average_ai_time(self, days: int = 7) -> float:
        """获取平均AI生成时长"""
        if not self._metrics:
            return 0.0
        
        cutoff = datetime.now().timestamp() - (days * 24 * 3600)
        recent_metrics = [
            m for m in self._metrics 
            if datetime.fromisoformat(m.timestamp).timestamp() > cutoff
        ]
        
        if not recent_metrics:
            return 0.0
        
        return sum(m.ai_generation_time for m in recent_metrics) / len(recent_metrics)

    def get_today_stats(self) -> Dict:
        """获取今日统计"""
        today = date.today().isoformat()
        stats = self._daily_stats.get(today, {})
        
        if not stats or stats.get('total_replies', 0) == 0:
            return {
                'total_replies': 0,
                'avg_reply_time': 0.0,
                'avg_ai_time': 0.0,
                'min_time': 0.0,
                'max_time': 0.0
            }
        
        return {
            'total_replies': stats['total_replies'],
            'avg_reply_time': round(stats['total_time'] / stats['total_replies'], 2),
            'avg_ai_time': round(stats['total_ai_time'] / stats['total_replies'], 2),
            'min_time': round(stats['min_time'], 2) if stats['min_time'] != float('inf') else 0.0,
            'max_time': round(stats['max_time'], 2)
        }

    def get_performance_summary(self) -> str:
        """获取性能摘要"""
        today_stats = self.get_today_stats()
        avg_7d = self.get_average_reply_time(7)
        avg_ai_7d = self.get_average_ai_time(7)
        
        lines = [
            "📊 性能监控摘要",
            "",
            "📅 今日统计:",
            f"  回复次数: {today_stats['total_replies']}",
            f"  平均回复: {today_stats['avg_reply_time']:.2f}s",
            f"  平均AI生成: {today_stats['avg_ai_time']:.2f}s",
            f"  最快/最慢: {today_stats['min_time']:.2f}s / {today_stats['max_time']:.2f}s",
            "",
            "📈 7日平均:",
            f"  回复时长: {avg_7d:.2f}s",
            f"  AI生成: {avg_ai_7d:.2f}s",
            f"  历史记录: {len(self._metrics)} 条"
        ]
        
        return "\n".join(lines)

    def get_provider_comparison(self) -> Dict[str, Dict]:
        """获取不同AI提供商的性能对比"""
        provider_stats = defaultdict(lambda: {'count': 0, 'total_time': 0.0})
        
        for metric in self._metrics:
            if metric.provider:
                provider_stats[metric.provider]['count'] += 1
                provider_stats[metric.provider]['total_time'] += metric.ai_generation_time
        
        result = {}
        for provider, stats in provider_stats.items():
            result[provider] = {
                'count': stats['count'],
                'avg_time': round(stats['total_time'] / stats['count'], 3) if stats['count'] > 0 else 0
            }
        
        return result

    def export_daily_report(self) -> Dict:
        """导出日报数据（供NotificationService使用）"""
        today_stats = self.get_today_stats()
        return {
            'messages_replied': today_stats['total_replies'],
            'avg_reply_time': today_stats['avg_reply_time']
        }
