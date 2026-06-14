#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
统一路径工具 - 支持源码运行和 EXE 打包
"""

import sys
import os
from pathlib import Path


def get_app_root() -> Path:
    """
    获取应用根目录
    - 源码运行: 返回项目根目录（src 的父目录）
    - EXE 打包: 返回 EXE 文件所在目录
    """
    if getattr(sys, 'frozen', False):
        # PyInstaller 打包后
        return Path(sys.executable).parent
    else:
        # 源码运行：paths.py 在 src/utils/ 下，往上两级是项目根
        return Path(__file__).resolve().parent.parent.parent


def get_src_dir() -> Path:
    """获取 src 目录"""
    if getattr(sys, 'frozen', False):
        return get_app_root() / "src"
    else:
        return Path(__file__).resolve().parent.parent


def get_config_path() -> Path:
    """获取配置文件路径"""
    # 优先检查环境变量
    if 'XIANYU_APP_ROOT' in os.environ:
        return Path(os.environ['XIANYU_APP_ROOT']) / "src" / "config.json"
    return get_src_dir() / "config.json"


def get_data_dir() -> Path:
    """获取数据目录（存放临时图片、CSV等）"""
    if 'XIANYU_APP_ROOT' in os.environ:
        data_dir = Path(os.environ['XIANYU_APP_ROOT']) / "data"
    else:
        data_dir = get_app_root() / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def get_logs_dir() -> Path:
    """获取日志目录"""
    if 'XIANYU_APP_ROOT' in os.environ:
        logs_dir = Path(os.environ['XIANYU_APP_ROOT']) / "logs"
    else:
        logs_dir = get_app_root() / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    return logs_dir
