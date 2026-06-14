#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
标签页管理器 - 方案A：固定4个标签页

标签页布局：
  - 标签页1（固定）：首页搜索页
  - 标签页2（固定）：商品详情页（复用）
  - 标签页3（固定）：发布页（复用）
  - 标签页4（固定）：消息监控页
"""

import logging
from typing import Optional

logger = logging.getLogger(__name__)


class TabManager:
    """标签页管理器 - 管理4个固定标签页"""

    def __init__(self, browser_service):
        self.browser = browser_service

        # 标签页ID
        self.home_tab_id = None      # 标签页1：首页搜索页
        self.product_tab_id = None    # 标签页2：商品详情页
        self.publish_tab_id = None    # 标签页3：发布页
        self.message_tab_id = None    # 标签页4：消息监控页

        # 标签页类型映射
        self.tab_type_map = {}

    def initialize_tabs(self, skip_message_tab: bool = False):
        """初始化固定标签页
        
        Args:
            skip_message_tab: 是否跳过消息标签页（双浏览器模式下发布浏览器不需要消息标签）
        """
        tab_count = 3 if skip_message_tab else 4
        logger.info(f"初始化{tab_count}个固定标签页...")
        
        import time

        self.home_tab_id = self.browser.get_current_tab_id()
        self.tab_type_map[self.home_tab_id] = "home"
        logger.info(f"标签页1（首页）: {self.home_tab_id}")

        self.product_tab_id = self.browser.new_tab("about:blank")
        self.tab_type_map[self.product_tab_id] = "product"
        logger.info(f"标签页2（商品）: {self.product_tab_id}")

        publish_url = self.browser.config.get('xianyu', {}).get('publish_page_url', 'https://www.goofish.com/publish')
        self.publish_tab_id = self.browser.new_tab(publish_url)
        self.tab_type_map[self.publish_tab_id] = "publish"
        self.browser.switch_to_tab(self.publish_tab_id)
        time.sleep(2)
        page = self.browser.get_page()
        if page.url == "about:blank" or "publish" not in page.url:
            logger.warning(f"发布页面未加载，重新导航: {publish_url}")
            page.get(publish_url)
            time.sleep(2)
        logger.info(f"标签页3（发布）: {self.publish_tab_id} - {page.url}")

        # 如果不跳过消息标签页，则初始化第4个标签页
        if not skip_message_tab:
            message_url = self.browser.config.get('xianyu', {}).get('message_page_url', 'https://www.goofish.com/im')
            self.message_tab_id = self.browser.new_tab(message_url)
            self.tab_type_map[self.message_tab_id] = "message"
            self.browser.switch_to_tab(self.message_tab_id)
            time.sleep(2)
            page = self.browser.get_page()
            if page.url == "about:blank" or "im" not in page.url:
                logger.warning(f"消息页面未加载，重新导航: {message_url}")
                page.get(message_url)
                time.sleep(2)
            logger.info(f"标签页4（消息）: {self.message_tab_id} - {page.url}")
        
        self.browser.switch_to_tab(self.home_tab_id)

        logger.info(f"✓ {tab_count}个固定标签页初始化完成")

    def get_tab_object(self, tab_id: str):
        """获取标签页对象"""
        return self.browser.get_tab_object(tab_id)

    def get_home_tab(self):
        """获取首页标签页对象"""
        return self.get_tab_object(self.home_tab_id)

    def get_product_tab(self):
        """获取商品标签页对象"""
        return self.get_tab_object(self.product_tab_id)

    def get_publish_tab(self):
        """获取发布标签页对象"""
        return self.get_tab_object(self.publish_tab_id)

    def get_message_tab(self):
        """获取消息标签页对象"""
        return self.get_tab_object(self.message_tab_id)

    def switch_to_home(self) -> bool:
        """切换到首页标签页"""
        if self.home_tab_id:
            return self.browser.switch_to_tab(self.home_tab_id)
        return False

    def switch_to_product(self) -> bool:
        """切换到商品标签页"""
        if self.product_tab_id:
            return self.browser.switch_to_tab(self.product_tab_id)
        return False

    def switch_to_publish(self) -> bool:
        """切换到发布标签页"""
        if self.publish_tab_id:
            return self.browser.switch_to_tab(self.publish_tab_id)
        return False

    def switch_to_message(self) -> bool:
        """切换到消息标签页"""
        if self.message_tab_id:
            return self.browser.switch_to_tab(self.message_tab_id)
        return False

    def get_home_tab_id(self) -> Optional[str]:
        """获取首页标签页ID"""
        return self.home_tab_id

    def get_product_tab_id(self) -> Optional[str]:
        """获取商品标签页ID"""
        return self.product_tab_id

    def get_publish_tab_id(self) -> Optional[str]:
        """获取发布标签页ID"""
        return self.publish_tab_id

    def get_message_tab_id(self) -> Optional[str]:
        """获取消息标签页ID"""
        return self.message_tab_id

    def get_tab_type(self, tab_id: str) -> Optional[str]:
        """获取标签页类型"""
        return self.tab_type_map.get(tab_id)

    def get_all_tab_ids(self) -> dict:
        """获取所有标签页ID"""
        return {
            "home": self.home_tab_id,
            "product": self.product_tab_id,
            "publish": self.publish_tab_id,
            "message": self.message_tab_id
        }
