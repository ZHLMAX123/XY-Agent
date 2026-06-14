# -*- coding: utf-8 -*-
import csv
import logging
import os
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

class ErrorLogger:
    """CSV 错误日志记录器"""

    def __init__(self, log_dir: str = "data/errors"):
        self.log_dir = Path(log_dir)
        self.log_file = self.log_dir / "reply_errors.csv"
        self._init_csv()

    def _init_csv(self):
        """初始化 CSV 文件"""
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            
            if not self.log_file.exists():
                with open(self.log_file, 'w', newline='', encoding='utf-8-sig') as f:
                    writer = csv.writer(f)
                    writer.writerow(['timestamp', 'contact_name', 'error_type', 'error_message', 'robot_name'])
        except Exception as e:
            logger.error(f"初始化错误日志失败: {e}")

    def log_error(self, contact: str, error_type: str, message: str, robot_name: str = "Robot"):
        """记录错误"""
        try:
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open(self.log_file, 'a', newline='', encoding='utf-8-sig') as f:
                writer = csv.writer(f)
                writer.writerow([timestamp, contact, error_type, message, robot_name])
            logger.error(f"CSV已记录错误: {contact} - {error_type}")
        except Exception as e:
            logger.error(f"写入CSV日志失败: {e}")
