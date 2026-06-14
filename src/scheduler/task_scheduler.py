#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
定时任务调度器
使用 APScheduler 管理定时任务
"""

import logging
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

logger = logging.getLogger(__name__)


class TaskScheduler:
    """任务调度器"""

    def __init__(self, config: dict):
        self.config = config
        self.scheduler = BackgroundScheduler()
        self.is_running = False

    def add_message_poll_task(self, callback, interval: int = None):
        """
        添加消息轮询任务

        Args:
            callback: 轮询回调函数
            interval: 轮询间隔（秒）
        """
        if interval is None:
            interval = self.config.get('polling', {}).get('message_interval', 3)

        self.scheduler.add_job(
            callback,
            trigger=IntervalTrigger(seconds=interval),
            id='message_poll',
            replace_existing=True
        )
        logger.info(f"消息轮询任务已添加，间隔: {interval}秒")

    def add_login_check_task(self, callback, interval: int = None):
        """
        添加登录状态检查任务

        Args:
            callback: 检查回调函数
            interval: 检查间隔（秒）
        """
        if interval is None:
            interval = self.config.get('polling', {}).get('login_check_interval', 300)

        self.scheduler.add_job(
            callback,
            trigger=IntervalTrigger(seconds=interval),
            id='login_check',
            replace_existing=True
        )
        logger.info(f"登录检查任务已添加，间隔: {interval}秒")

    def start(self):
        """启动调度器"""
        if not self.is_running:
            self.scheduler.start()
            self.is_running = True
            logger.info("任务调度器已启动")

    def stop(self):
        """停止调度器"""
        if self.is_running:
            self.scheduler.shutdown(wait=False)
            self.is_running = False
            logger.info("任务调度器已停止")

    def pause_job(self, job_id: str):
        """暂停指定任务"""
        self.scheduler.pause_job(job_id)
        logger.info(f"任务 {job_id} 已暂停")

    def resume_job(self, job_id: str):
        """恢复指定任务"""
        self.scheduler.resume_job(job_id)
        logger.info(f"任务 {job_id} 已恢复")

    def remove_job(self, job_id: str):
        """移除指定任务"""
        self.scheduler.remove_job(job_id)
        logger.info(f"任务 {job_id} 已移除")
