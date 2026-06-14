#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Data Sync Service - 主程序入口
自动数据同步系统
"""

import json
import logging
import argparse
from pathlib import Path
from gui.app import XianyuRPAApp
from services.logger_utils import LongRunLogger

def setup_basic_logging():
    """设置基础日志"""
    log_dir = Path(__file__).parent.parent / 'logs'
    log_dir.mkdir(exist_ok=True)
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_dir / 'app.log', encoding='utf-8'),
            logging.StreamHandler()
        ]
    )

def load_config():
    config_path = Path(__file__).parent / 'config.json'
    with open(config_path, 'r', encoding='utf-8') as f:
        return json.load(f)

def main():
    parser = argparse.ArgumentParser(description='数据同步服务启动程序')
    parser.add_argument('--long-run', action='store_true', help='启用24小时长跑模式（自动分割日志+状态监控）')
    args = parser.parse_args()

    if args.long_run:
        logger_manager = LongRunLogger()
        logger_manager.setup()
        logger_manager.start_monitoring(interval=600)
        logging.info("🚀 已启动长跑模式")
    else:
        setup_basic_logging()

    logger = logging.getLogger(__name__)
    logger.info("启动闲鱼运营 Agent...")

    # 知识库直接读本地 chroma_db（由 build_kb.py 从 CSV 构建），不再从服务器拉取

    # 加载配置
    config = load_config()
    logger.info("配置加载完成")

    # 启动GUI应用(传入 config_path，让 GUI 里改的配置能持久化到文件)
    app = XianyuRPAApp(config, config_path=Path(__file__).parent / 'config.json')
    
    try:
        app.run()
    finally:
        if args.long_run:
            logger_manager.stop_monitoring()


if __name__ == '__main__':
    main()
