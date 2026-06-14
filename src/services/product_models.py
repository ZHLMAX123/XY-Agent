#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
商品数据模型
从 product_service.py 中提取的数据结构，扩充了价格区分和更多业务字段。
"""

from dataclasses import dataclass, asdict, field
from typing import List


@dataclass
class ProductInfo:
    """商品信息数据类"""
    source_url: str = ""                  # 来源URL
    title: str = ""
    description: str = ""
    price: float = 0.0                    # 兼容旧字段
    current_price: float = 0.0           # 当前价格 (小刀价/优惠价)
    original_price: float = 0.0          # 原价 (直接买价格)
    has_xiaodao: bool = False             # 是否有小刀价
    image_urls: List[str] = field(default_factory=list)
    local_images: List[str] = field(default_factory=list)
    category: str = "其他技能服务"
    pricing_method: str = "元/次"         # 计价方式
    location: str = ""
    shipping: str = "包邮"               # 默认包邮，会根据对标商品调整
    source_shipping: str = ""            # 对标商品的发货方式
    source_category: str = ""            # 对标商品的分类
    want_count: int = 0                  # 想要数
    exposure_count: int = 0              # 曝光数
    want_exposure_ratio: float = 0.0     # 想要/曝光比值
    browse_count: int = 0                # 浏览数
    duration: str = ""                   # 预计工期
    after_sales: str = ""                # 售后服务
    forbidden_words_found: List[str] = field(default_factory=list)  # 检测到的违禁词
    is_dedup: bool = False               # 是否重复

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class CompetitorProductData:
    """对标商品完整数据（用于导出）"""
    url: str = ""                        # 商品链接
    title: str = ""                      # 商品标题
    description: str = ""               # 商品文案
    image_urls: List[str] = field(default_factory=list)  # 商品图片 URL 列表
    category: str = ""                   # 商品分类
    estimated_duration: str = ""         # 预计工期
    pricing_method: str = ""             # 计价方式
    price: float = 0.0                   # 兼容旧字段
    current_price: float = 0.0          # 当前价格 (小刀价/优惠价)
    original_price: float = 0.0         # 原价 (直接买价格)
    has_xiaodao: bool = False            # 是否有小刀价
    location: str = ""                   # 发布地区
    want_count: int = 0                  # 想要数
    exposure_count: int = 0              # 曝光数
    browse_count: int = 0                # 浏览数
    duration: str = ""                   # 预计工期（别名，与 estimated_duration 保持一致）
    after_sales: str = ""                # 售后服务
    forbidden_words_found: List[str] = field(default_factory=list)  # 检测到的违禁词
    is_dedup: bool = False               # 是否重复
    extracted_at: str = ""               # 提取时间

    def to_dict(self) -> dict:
        return asdict(self)
