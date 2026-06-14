#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
商品上架服务
负责竞品信息提取、图片下载、商品发布
基于闲鱼页面 DOM 结构分析 (2026-01-12)
"""

import json
import logging
import time
import random
import requests
import os
import re
from pathlib import Path
from typing import List, Dict, Optional
from dataclasses import dataclass, asdict
from PIL import Image
import pillow_avif

logger = logging.getLogger(__name__)


@dataclass
class ProductInfo:
    """商品信息数据类"""
    source_url: str = ""  # 来源URL
    title: str = ""
    description: str = ""
    price: float = 0.0
    original_price: float = 0.0
    image_urls: List[str] = None
    local_images: List[str] = None
    category: str = "其他技能服务"
    pricing_method: str = "元/次"
    location: str = ""
    shipping: str = "包邮"  # 默认包邮，会根据对标商品调整
    source_shipping: str = ""  # 对标商品的发货方式
    source_category: str = ""  # 对标商品的分类
    want_count: int = 0  # 想要数
    exposure_count: int = 0  # 曝光数
    want_exposure_ratio: float = 0.0  # 想要/曝光比值

    def __post_init__(self):
        if self.image_urls is None:
            self.image_urls = []
        if self.local_images is None:
            self.local_images = []


@dataclass
class CompetitorProductData:
    """对标商品完整数据（用于导出）"""
    url: str = ""                      # 商品链接
    title: str = ""                    # 商品标题
    description: str = ""              # 商品文案
    image_urls: List[str] = None       # 商品图片 URL 列表
    category: str = ""                 # 商品分类
    estimated_duration: str = ""       # 预计工期
    pricing_method: str = ""           # 计价方式
    price: float = 0.0                 # 价格
    original_price: float = 0.0        # 原价
    location: str = ""                 # 发布地区
    want_count: int = 0                # 想要数
    exposure_count: int = 0            # 曝光数
    extracted_at: str = ""             # 提取时间
    
    def __post_init__(self):
        if self.image_urls is None:
            self.image_urls = []


class ProductService:
    """商品上架服务"""

    # 闲鱼发布页面 URL
    PUBLISH_URL = "https://www.goofish.com/publish"

    # 用户指定的精确 XPath 常量
    USER_XPATHS = {
        'search_input': '/html/body/div[2]/div[1]/header/div[2]/form/input',
        'search_results': '/html/body/div[2]/div[2]/div[2]/div[3]',
        # 搜索结果商品列表：基础路径 + /a[1], /a[2]...
        'product_item_base': '/html/body/div[2]/div[2]/div[2]/div[3]/a',
        
        'detail': {
            'location': '/html/body/div[2]/div[2]/div[2]/div[1]/a/div/div[2]/div[2]/div[1]',
            'price': '/html/body/div[2]/div[2]/div[2]/div[2]/div[2]/div[2]/div[1]/div/div[2]',
            'shipping': '/html/body/div[2]/div[2]/div[2]/div[2]/div[2]/div[2]/div[1]/div/div[3]/div[2]',
            'desc_container': '/html/body/div[2]/div[2]/div[2]/div[2]/div[2]/div[3]/div[1]/div',
            # 描述内容在 desc_container 下的 span/span[i]/span
            'want_count': '/html/body/div[2]/div[2]/div[2]/div[2]/div[2]/div[2]/div[2]/div[1]',
            'exposure_count': '/html/body/div[2]/div[2]/div[2]/div[2]/div[2]/div[2]/div[2]/div[3]',
            'duration': '/html/body/div[2]/div[2]/div[2]/div[2]/div[2]/div[3]/div[2]/div[1]',
            'pricing': '/html/body/div[2]/div[2]/div[2]/div[2]/div[2]/div[3]/div[2]/div[2]/div[1]', # 计价方式标签
            'pricing_value': '/html/body/div[2]/div[2]/div[2]/div[2]/div[2]/div[3]/div[2]/div[2]/div[3]', # 计价方式值
        },
        'images': {
            # 概览图点击
            'thumb': '/html/body/div[2]/div[2]/div[2]/div[2]/div[1]/div[2]/div[1]/div[3]/div/div/div/div/div[2]/div/div/img',
            # 预览大图
            'preview_main': '/html/body/div[4]/div/div[2]/div/div[1]/div/div/div/img',
            # 下一张按钮
            'next_btn': '/html/body/div[5]/div[2]/span/svg',
            'next_btn_container': '/html/body/div[5]/div[2]', # 用于检查 disabled 类
        },
        'publish': {
            'post_idle_btn': '/html/body/div[2]/div[2]/div[3]/div/div[2]/a[1]/div[1]/img',
            'upload_btn': '/html/body/div[2]/div[2]/div[1]/form/div/div[2]/div[2]/div/div[2]/div/div/div/span/div/span/div/div/span',
            'desc_input': '/html/body/div[2]/div[2]/div[1]/form/div/div[2]/div[3]/div/div[2]/div/div/div/div[1]',
            'price_input': '/html/body/div[2]/div[2]/div[1]/form/div/div[4]/div[2]/div[1]/div[1]/div[1]/div[2]/div[1]/div[1]/span[1]/input[1]',
            'orig_price_input': '/html/body/div[2]/div[2]/div[1]/form/div/div[4]/div[2]/div[1]/div[2]/div[1]/div[2]/div[1]/div[1]/span[1]/input[1]',
            # 规格类型相关
            'spec_type_btn': '/html/body/div[2]/div[2]/div[1]/form/div/div[3]/div[2]/div[4]/button/span',
            'spec_select_first': '/html/body/div[2]/div[2]/div[1]/form/div/div[3]/div[2]/div[1]/div/div[2]/div[1]/div[1]/div[1]/div/span[2]',
            'shipping_btn': '/html/body/div[2]/div[2]/div[1]/form/div/div[6]/div[2]/div[1]/div/div[1]/div[1]/label[1]/span[2]',
            
            # 地址定位
            'location_btn': '/html/body/div[2]/div[2]/div[1]/form/div/div[6]/div[2]/div[2]/div/div/div[2]/div/div/div',
            'location_search': '/html/body/div[4]/div/div[2]/div/div[1]/div/div[2]/div[2]/div[3]/input',
            'location_options_container': '/html/body/div[6]',
            'location_result_1': '/html/body/div[6]/div[1]',
            
            'publish_submit': '/html/body/div[2]/div[2]/div[2]/button',
            
            # 分类与计价修正
            'category_warning': '/html/body/div[2]/div[2]/div[1]/form/div/div[2]/div[4]/div[2]',
            'category_label_db': '/html/body/div[2]/div[2]/div[1]/form/div/div[2]/div[4]/div[1]/div/div/div[2]/div/div/div/div/span[2]',
            'category_dropdown': '/html/body/div[7]/div/div/div[2]/div[1]/div/div',
            'pricing_trigger': '/html/body/div[2]/div[2]/div[1]/form/div/div[2]/div[4]/div/div[2]/div/div[2]/div/div/div/div/span[2]',
            'pricing_options': '/html/body/div[8]/div/div/div[2]/div/div/div',
        }
    }

    # 类目选项（可在网页端发布的）
    # 基于实际DOM下拉框获取的完整列表
    ALLOWED_CATEGORIES = [
        "其他技能服务",
        "市场调研服务",
        "软件/程序/网站开发",
        "其它互联网/软硬件相关服务",
        "其他服务",
        "IT/编程/计算机考试培训",
        "文章/软文写作服务",
        "office办公制作",
        "AI标注服务",
        "报表",
    ]
    
    # 对标商品分类 → 网页端可发布类目 的兜底映射(按需自行扩展)
    CATEGORY_FALLBACK_MAP = {
        "设计服务": "其他技能服务",
        "文案写作": "文章/软文写作服务",
        "软件开发": "软件/程序/网站开发",
    }

    def _adjust_category(self, source_category: str = "") -> str:
        """根据对标分类做兜底映射"""
        if not source_category:
            return "其他技能服务"

        for key, fallback in self.CATEGORY_FALLBACK_MAP.items():
            if key in source_category:
                return fallback

        if source_category in self.ALLOWED_CATEGORIES:
            return source_category

        return "其他技能服务"

    # 计价方式选项
    PRICING_METHODS = ["元/次", "元/起", "元/时", "其他"]

    # 城市到优质区域映射表
    # 优先定位到大学城或科技园区（目标客群集中）
    CITY_LOCATION_MAP = {
        "北京": "海淀区",
        "上海": "杨浦区",
        "广州": "番禺区",
        "深圳": "南山区",
        "重庆": "沙坪坝区",
        # 新一线城市
        "杭州": "西湖区",
        "成都": "武侯区",
        "武汉": "洪山区",
        "西安": "雁塔区",
        "南京": "江宁区",
        "天津": "南开区",
        "苏州": "姑苏区",
        "长沙": "岳麓区",
        "郑州": "金水区",
        "东莞": "松山湖区",
        "青岛": "崂山区",
        "沈阳": "浑南区",
        "宁波": "鄞州区",
        "厦门": "思明区",
        "无锡": "滨湖区",
        "合肥": "蜀山区",
        "大连": "甘井子区",
        "佛山": "南海区",
        "福州": "鼓楼区",
        "哈尔滨": "南岗区",
        "济南": "历下区",
        "昆明": "五华区",
        "贵阳": "南明区",
        "太原": "小店区",
        "南昌": "红谷滩区",
        "南宁": "青秀区",
        "长春": "朝阳区",
    }

    def __init__(self, browser_service, config: dict, tab_manager=None):
        self.browser = browser_service
        self.config = config
        self.tab_manager = tab_manager
        self.temp_dir = Path(__file__).parent.parent.parent / 'data' / 'temp_images'
        self.temp_dir.mkdir(parents=True, exist_ok=True)

        # 已发布商品记录
        self.published_records_file = Path(__file__).parent.parent.parent / 'data' / 'published_records.json'
        self.published_records = self._load_published_records()

    def _get_tab(self, tab_type: str = 'default'):
        """
        获取对应的标签页对象
        
        Args:
            tab_type: 'home', 'product', 'publish' or 'default'
        """
        if self.tab_manager:
            if tab_type == 'home':
                return self.tab_manager.get_home_tab() or self.browser.get_page()
            elif tab_type == 'product':
                return self.tab_manager.get_product_tab() or self.browser.get_page()
            elif tab_type == 'publish':
                return self.tab_manager.get_publish_tab() or self.browser.get_page()
        return self.browser.get_page()

    def _random_delay(self, min_sec: float = 1.0, max_sec: float = 3.0):
        """添加随机延时，避免反爬"""
        time.sleep(random.uniform(min_sec, max_sec))

    # ==================== 去重功能 ====================

    def search_products(self, keyword: str, max_results: int = 10) -> List[str]:
        """
        在闲鱼搜索关键词并返回商品URL列表
        
        Args:
            keyword: 搜索关键词
            max_results: 最多返回的商品数量
            
        Returns:
            商品URL列表
        """
        page = self._get_tab('home')
        product_urls = []

        try:
            logger.info(f"搜索关键词: {keyword}")
            if "goofish.com" not in page.url:
                page.get("https://www.goofish.com/")
            self._random_delay(2, 3)

            search_input = page.ele('css:input[placeholder*="搜索"]', timeout=5) or \
                          page.ele('css:input[class*="search"]', timeout=3) or \
                          page.ele('css:input[type="text"]', timeout=3)

            if not search_input:
                logger.error("未找到搜索框")
                return []

            search_input.clear()
            self._random_delay(0.5, 1)
            for char in keyword:
                search_input.input(char)
                time.sleep(random.uniform(0.1, 0.3))
            logger.info(f"已输入关键词: {keyword}")
            self._random_delay(1, 2)

            search_btn = page.ele('css:button[type="submit"]', timeout=3) or \
                        page.ele('text:搜索', timeout=3)
            if search_btn:
                search_btn.click()
                logger.info("已点击搜索按钮")
            else:
                search_input.input('\n')
                logger.info("已按回车搜索")

            self._random_delay(3, 5)

            item_links = page.eles('css:a[href*="/item?id="]', timeout=5)
            logger.info(f"找到 {len(item_links)} 个商品链接")

            seen_ids = set()
            for link in item_links:
                href = link.attr('href')
                if href and '/item?id=' in href:
                    if not href.startswith('http'):
                        href = 'https://www.goofish.com' + href
                    import re
                    id_match = re.search(r'id=(\d+)', href)
                    if id_match:
                        item_id = id_match.group(1)
                        if item_id not in seen_ids:
                            seen_ids.add(item_id)
                            product_urls.append(f"https://www.goofish.com/item?id={item_id}")
                            if len(product_urls) >= max_results:
                                break

            logger.info(f"提取到 {len(product_urls)} 个有效商品URL")
            return product_urls

        except Exception as e:
            logger.error(f"搜索商品失败: {e}")
            return []

    # ==================== 去重功能 ====================

    def _load_published_records(self) -> List[Dict]:
        """
        从 JSON 文件加载已发布商品记录

        Returns:
            已发布记录列表
        """
        try:
            if self.published_records_file.exists():
                with open(self.published_records_file, 'r', encoding='utf-8') as f:
                    records = json.load(f)
                logger.info(f"已加载 {len(records)} 条发布记录")
                return records
            else:
                # 文件不存在，创建空列表
                self.published_records_file.parent.mkdir(parents=True, exist_ok=True)
                with open(self.published_records_file, 'w', encoding='utf-8') as f:
                    json.dump([], f, ensure_ascii=False, indent=2)
                return []
        except Exception as e:
            logger.warning(f"加载发布记录失败: {e}")
            return []

    def _save_published_record(self, product_url: str, title: str):
        """
        保存新发布的商品记录

        Args:
            product_url: 商品URL
            title: 商品标题
        """
        try:
            from datetime import datetime

            record = {
                "url": product_url,
                "title": title,
                "published_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }

            self.published_records.append(record)

            with open(self.published_records_file, 'w', encoding='utf-8') as f:
                json.dump(self.published_records, f, ensure_ascii=False, indent=2)

            logger.info(f"已保存发布记录: {title}")
        except Exception as e:
            logger.error(f"保存发布记录失败: {e}")

    def is_already_published(self, product_url: str) -> bool:
        """
        检查该 URL 是否已发布过

        Args:
            product_url: 商品URL

        Returns:
            是否已发布
        """
        for record in self.published_records:
            if record.get("url") == product_url:
                return True
        return False

    # ==================== 竞品信息提取 ====================

    def quick_check_want_count(self, product_url: str) -> tuple:
        """快速检查商品想要数，用于初步筛选"""
        page = self._get_tab('product')
        try:
            page.get(product_url)
            self._random_delay(1.5, 2.5)
            
            import re
            want_elements = page.eles('text:想要', timeout=3)
            for elem in want_elements:
                text = elem.text.strip()
                if '想要' in text:
                    want_match = re.search(r'(\d+)\s*人想要', text)
                    if want_match:
                        want_count = int(want_match.group(1))
                        logger.info(f"快速检测 - 想要数: {want_count}")
                        return want_count, True
            
            want_elem = page.ele('css:[class*="want"]', timeout=2)
            if want_elem:
                want_text = want_elem.text.strip()
                want_match = re.search(r'(\d+)', want_text)
                if want_match:
                    want_count = int(want_match.group(1))
                    logger.info(f"快速检测 - 想要数: {want_count}")
                    return want_count, True
            
            return 0, False
        except Exception as e:
            logger.warning(f"快速检测想要数失败: {e}")
            return 0, False

    def extract_images_via_preview(self, page) -> List[str]:
        """
        通过图片预览弹窗轮播获取商品图片（精准版）
        策略：点击主图 -> 预览弹窗 -> 循环点击下一张(SVG) -> 直到按钮变灰
        """
        image_urls = []
        try:
            # 1. 点击缩略图/主图打开预览
            thumb_xpath = self.USER_XPATHS['images']['thumb']
            main_image = page.ele(f'xpath:{thumb_xpath}', timeout=2)
            
            if not main_image:
                logger.warning("未找到商品缩略图，尝试备用路径...")
                # 尝试备用：第一张详情图
                main_image = page.ele('css:.slick-active img', timeout=1)
            
            if not main_image:
                logger.error("无法找到可点击的商品图片")
                return []
                
            main_image.click()
            time.sleep(1) # 等待弹窗动画

            # 2. 循环获取图片
            max_images = 15
            for i in range(max_images):
                # 获取当前大图
                preview_xpath = self.USER_XPATHS['images']['preview_main']
                preview_img = page.ele(f'xpath:{preview_xpath}', timeout=1)
                
                if preview_img:
                    src = preview_img.attr('src')
                    if src:
                        if src.startswith('//'): src = 'https:' + src
                        if src not in image_urls:
                            image_urls.append(src)
                            logger.info(f"提取图片 {len(image_urls)}: {src[:40]}...")

                # 检查下一张按钮状态
                next_btn_container_xpath = self.USER_XPATHS['images']['next_btn_container']
                next_btn_container = page.ele(f'xpath:{next_btn_container_xpath}', timeout=0.5)
                
                # 如果容器包含 disabled 类，说明是最后一张
                if next_btn_container and 'disabled' in (next_btn_container.attr('class') or ''):
                    logger.info("已到达最后一张图片")
                    break
                    
                # 点击下一张
                next_btn_xpath = self.USER_XPATHS['images']['next_btn']
                next_btn = page.ele(f'xpath:{next_btn_xpath}', timeout=1)
                
                if next_btn:
                    next_btn.click()
                    time.sleep(0.5) # 等待切换
                else:
                    break

            # 关闭弹窗
            try:
                page.actions.key_down('Escape').key_up('Escape')
                time.sleep(0.5)
            except:
                pass
                
            return image_urls

        except Exception as e:
            logger.error(f"预览图提取失败: {e}")
            return []

    def extract_product_info(self, product_url: str, check_quality: bool = True) -> Optional[ProductInfo]:
        """
        提取商品信息（严格遵循用户Xpath和流程）
        流程：
        1. 提取想要数/浏览数 -> 2. 优质判断 -> 3. 提取详情
        """
        page = self._get_tab('product')
        
        try:
            logger.info(f"正在访问: {product_url}")
            page.get(product_url)
            self._random_delay(1.5, 2.0)
            
            product = ProductInfo(source_url=product_url)
            
            # --- 第一步：指标提取与初筛 ---
            # 想要数
            want_xpath = self.USER_XPATHS['detail']['want_count']
            want_elem = page.ele(f'xpath:{want_xpath}', timeout=2)
            if want_elem:
                import re
                match = re.search(r'(\d+)', want_elem.text)
                if match:
                    product.want_count = int(match.group(1))
            
            # 浏览数
            exp_xpath = self.USER_XPATHS['detail']['exposure_count']
            exp_elem = page.ele(f'xpath:{exp_xpath}', timeout=2)
            if exp_elem:
                match = re.search(r'(\d+)', exp_elem.text)
                if match:
                    product.exposure_count = int(match.group(1))
            
            # 计算比值
            if product.exposure_count > 0:
                product.want_exposure_ratio = product.want_count / product.exposure_count
            
            logger.info(f"指标检测: 想要 {product.want_count} / 浏览 {product.exposure_count} (比值 {product.want_exposure_ratio:.3f})")
            
            # 优质判断 (想要>100 且 比值>0.1)
            if check_quality:
                is_quality = (product.want_count > 100 and product.want_exposure_ratio > 0.1)
                if not is_quality:
                    logger.warning(f"❌ 商品未达到优质标准，跳过提取")
                    return None
                else:
                    logger.info("✅ 判定为优质商品，开始完整提取...")
            else:
                 logger.info("⚠️ 测试模式：跳过优质判断，强制提取...")

            # --- 第二步：完整信息提取 ---
            
            # 1. 标题 (尝试h1)
            title_elem = page.ele('css:h1', timeout=1)
            if title_elem:
                product.title = title_elem.text.strip()
            
            # 2. 价格
            price_xpath = self.USER_XPATHS['detail']['price']
            price_elem = page.ele(f'xpath:{price_xpath}', timeout=1)
            if price_elem:
                import re
                match = re.search(r'(\d+(\.\d+)?)', price_elem.text)
                if match:
                    product.price = float(match.group(1))

            # 3. 描述 (多 span 拼接)
            desc_container_xpath = self.USER_XPATHS['detail']['desc_container']
            desc_container = page.ele(f'xpath:{desc_container_xpath}', timeout=1)
            if desc_container:
                # 遍历所有 span 子元素
                spans = desc_container.eles('xpath:.//span', timeout=1)
                desc_lines = []
                for span in spans:
                    text = span.text.strip()
                    if text:
                        desc_lines.append(text)
                # 去重并拼接
                # 闲鱼有时候嵌套多层span导致重复，简单去重
                unique_lines = []
                last_line = ""
                for line in desc_lines:
                    if line != last_line:
                        unique_lines.append(line)
                        last_line = line
                product.description = "\n".join(unique_lines)
                logger.info(f"描述提取成功: {len(product.description)} 字符")

            # 4. 图片提取 (预览轮播)
            product.image_urls = self.extract_images_via_preview(page)
            
            # 5. 地点 & 发货
            loc_xpath = self.USER_XPATHS['detail']['location']
            loc_elem = page.ele(f'xpath:{loc_xpath}', timeout=1)
            if loc_elem:
                product.location = loc_elem.text.strip()
                
            ship_xpath = self.USER_XPATHS['detail']['shipping']
            ship_elem = page.ele(f'xpath:{ship_xpath}', timeout=1)
            if ship_elem:
                product.source_shipping = ship_elem.text.strip()

            # 6. 预计工期 (可选)
            duration_xpath = self.USER_XPATHS['detail']['duration']
            # 工期可能分散在多个div字里，直接取父级文本尝试
            duration_elem = page.ele(f'xpath:{duration_xpath}', timeout=1)
            if duration_elem:
                full_text = duration_elem.text
                if "预计工期" in full_text:
                    # 尝试提取 "1-3天" 这种格式
                    # XPath 指向的是整个"预计工期 1-3天"的容器或label
                    pass 

            return product
            
        except Exception as e:
            logger.error(f"提取异常: {e}")
            return None

    def extract_product_metrics(self, product: ProductInfo):
        """
        提取商品数据指标（想要数、浏览数）
        闲鱼格式: "180人想要|1064浏览"
        
        Args:
            product: ProductInfo 对象，将被填充指标数据
        """
        page = self._get_tab('product')

        try:
            import re
            
            page_text = ""
            try:
                page_text = page.ele('css:body', timeout=1).text or ""
            except Exception:
                page_text = ""

            match = re.search(r'(\d+)\s*人想要\s*\|\s*(\d+)\s*浏览', page_text)
            if match:
                product.want_count = int(match.group(1))
                product.exposure_count = int(match.group(2))
                logger.info(f"想要数: {product.want_count} | 浏览数: {product.exposure_count}")
            else:
                want_match = re.search(r'(\d+)\s*人想要', page_text)
                if want_match:
                    product.want_count = int(want_match.group(1))
                    logger.info(f"想要数: {product.want_count}")
                browse_match = re.search(r'(\d+)\s*浏览', page_text)
                if browse_match:
                    product.exposure_count = int(browse_match.group(1))
                    logger.info(f"浏览数: {product.exposure_count}")

            if product.want_count == 0:
                want_elem = page.ele('css:[class*="want"]', timeout=1)
                if want_elem:
                    want_text = want_elem.text.strip()
                    want_match = re.search(r'(\d+)', want_text)
                    if want_match:
                        product.want_count = int(want_match.group(1))
                        logger.info(f"想要数: {product.want_count}")
            
            if product.exposure_count == 0:
                browse_selectors = [
                    'text:浏览',
                    'css:[class*="browse"]',
                    'css:[class*="exposure"]',
                    'css:[class*="view"]',
                ]
                
                for selector in browse_selectors:
                    if selector.startswith('text:'):
                        browse_elements = page.eles(selector, timeout=1)
                        for elem in browse_elements:
                            text = elem.text.strip()
                            if '浏览' in text:
                                browse_match = re.search(r'(\d+)\s*浏览', text)
                                if browse_match:
                                    product.exposure_count = int(browse_match.group(1))
                                    logger.info(f"浏览数: {product.exposure_count} (选择器: {selector})")
                                    break
                        if product.exposure_count > 0:
                            break
                    else:
                        browse_elem = page.ele(selector, timeout=1)
                        if browse_elem:
                            browse_text = browse_elem.text.strip()
                            browse_match = re.search(r'(\d+)', browse_text)
                            if browse_match:
                                product.exposure_count = int(browse_match.group(1))
                                logger.info(f"浏览数: {product.exposure_count} (选择器: {selector})")
                                break
                    if product.exposure_count > 0:
                        break
            
            if product.exposure_count == 0:
                logger.warning("未提取到浏览数，可能页面结构已变化或元素未加载")

            if product.exposure_count > 0:
                product.want_exposure_ratio = product.want_count / product.exposure_count
                logger.info(f"想要/浏览比值: {product.want_exposure_ratio:.4f}")
            else:
                product.want_exposure_ratio = 0.0

        except Exception as e:
            logger.warning(f"提取数据指标失败: {e}")

    SEARCH_KEYWORDS = [
        '示例关键词',
    ]

    # 违禁词列表（对标商品检测用）
    # 包含这些词的商品将被跳过，不进行对标
    FORBIDDEN_KEYWORDS = [
        # 平台违规 / 外站引流(命中则跳过该对标商品)
        '加微信', '走线下', '私下交易', '外站',
    ]

    # 阻止关键词（筛选数据包/教程类用）
    BLOCKED_KEYWORDS = [
        '教程', '资料', '合集', '课程', '学习', '入门', '进阶',
        '网盘', '百度云', '视频', 'PDF', '电子书', '素材包',
        '模板', '源码', '代码', '知识库', '资源', '全套',
        'excel', '表格', 'Excel', 'EXCEL',
    ]
    
    MIN_PRICE = 5.0
    MIN_WANT_COUNT = 100

    def search_products_multi(self, max_per_keyword: int = 30) -> List[str]:
        """使用多个关键词搜索商品"""
        all_urls = []
        seen_ids = set()
        
        for keyword in self.SEARCH_KEYWORDS:
            logger.info(f"搜索关键词: {keyword}")
            urls = self.search_products(keyword, max_per_keyword)
            for url in urls:
                import re
                id_match = re.search(r'id=(\d+)', url)
                if id_match:
                    item_id = id_match.group(1)
                    if item_id not in seen_ids:
                        seen_ids.add(item_id)
                        all_urls.append(url)
            self._random_delay(2, 4)

        logger.info(f"多关键词搜索完成，共找到 {len(all_urls)} 个不重复商品")
        return all_urls

    def contains_forbidden_keywords(self, text: str) -> tuple:
        """
        检测文本是否包含违禁词

        Args:
            text: 待检测的文本

        Returns:
            (是否包含违禁词, 检测到的违禁词列表)
        """
        if not text:
            return False, []

        text_lower = text.lower()
        found_keywords = []

        for keyword in self.FORBIDDEN_KEYWORDS:
            if keyword.lower() in text_lower:
                found_keywords.append(keyword)

        return len(found_keywords) > 0, found_keywords

    def check_forbidden_in_product(self, product: ProductInfo) -> tuple:
        """
        检测商品是否包含违禁词（用于对标商品筛选）

        Args:
            product: 商品信息对象

        Returns:
            (是否包含违禁词, 原因说明)
        """
        combined_text = f"{product.title} {product.description}".lower()

        # 检测违禁词
        has_forbidden, keywords = self.contains_forbidden_keywords(combined_text)
        if has_forbidden:
            return True, f"【违禁词】包含禁止的关键词: {', '.join(keywords)}"

        return False, ""

    def is_quality_product(self, product: ProductInfo) -> tuple:
        """判断是否为优质竞品"""
        reasons = []

        # 首先检测违禁词
        has_forbidden, reason = self.check_forbidden_in_product(product)
        if has_forbidden:
            return False, reason

        combined_text = f"{product.title} {product.description}".lower()
        for keyword in self.BLOCKED_KEYWORDS:
            if keyword.lower() in combined_text:
                return False, f"【数据包/教程类】包含关键词: {keyword}"

        if product.price < self.MIN_PRICE:
            return False, f"【低价商品】价格({product.price})低于{self.MIN_PRICE}元"

        if product.want_count <= 100:
            reasons.append(f"想要数({product.want_count})未超过100")
        else:
            reasons.append(f"想要数({product.want_count})超过100 ✓")

        if product.exposure_count > 0:
            if product.want_exposure_ratio <= 0.1:
                reasons.append(f"想要/曝光比值({product.want_exposure_ratio:.4f})未超过0.1")
            else:
                reasons.append(f"想要/曝光比值({product.want_exposure_ratio:.4f})超过0.1 ✓")
        else:
            reasons.append("无曝光数据，跳过比值检查")

        is_quality = True
        if product.want_count <= 100:
            is_quality = False
        elif product.exposure_count > 0 and product.want_exposure_ratio <= 0.1:
            is_quality = False

        if is_quality:
            reason = "【优质竞品】" + "; ".join([r for r in reasons if "✓" in r])
        else:
            reason = "【普通竞品】" + "; ".join(reasons)

        return is_quality, reason

    # ==================== 图片下载 ====================

    def download_images(self, image_urls: List[str]) -> List[str]:
        """
        下载图片到本地临时目录

        Args:
            image_urls: 图片URL列表

        Returns:
            本地图片路径列表
        """
        # ✅ 修复图片重复问题：下载新图片前先清理临时目录
        self.cleanup_temp_images()
        
        local_paths = []
        headers = {
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36',
            'Referer': 'https://www.goofish.com/'
        }
        session = requests.Session()

        for i, url in enumerate(image_urls):
            try:
                logger.info(f"下载图片 {i+1}/{len(image_urls)}...")

                # 构造下载候选项：优先尝试原图（去后缀），失败则使用原始链接
                candidates = []
                
                # 1. 尝试构造去后缀的高清原图URL
                try:
                    high_res_url = re.sub(r'_\d+x\d+.*$', '', url)
                    high_res_url = re.sub(r'_.+\.(jpg|png|webp)$', r'.\1', high_res_url)
                    
                    # 只有当去后缀后的URL与原URL不同，且看起来像有效的图片链接时，才加入候选项
                    if high_res_url != url and any(high_res_url.lower().endswith(ext) for ext in ['.jpg', '.png', '.webp', '.avif', '.jpeg']):
                        # 补全协议
                        if high_res_url.startswith('//'):
                            high_res_url = 'https:' + high_res_url
                        elif not high_res_url.startswith('http'):
                            high_res_url = 'https://' + high_res_url
                        candidates.append(high_res_url)
                except:
                    pass

                # 2. 原始URL作为保底
                original_candidate = url
                if original_candidate.startswith('//'):
                    original_candidate = 'https:' + original_candidate
                elif not original_candidate.startswith('http'):
                    original_candidate = 'https://' + original_candidate
                candidates.append(original_candidate)

                # 依次尝试下载
                download_success = False
                response = None
                used_url = ""

                for target_url in candidates:
                    try:
                        # logger.info(f"尝试下载: {target_url}")
                        response = session.get(target_url, headers=headers, timeout=15)
                        response.raise_for_status()
                        download_success = True
                        used_url = target_url
                        break
                    except Exception as e:
                        # logger.warning(f"尝试下载失败 ({target_url}): {e}")
                        continue
                
                if not download_success:
                    logger.error(f"图片下载全失败: {url}")
                    continue

                if used_url != candidates[-1]:
                    logger.info(f"✓ 已获取高清原图: {used_url}")

                content_type = response.headers.get('content-type', '')
                if 'jpeg' in content_type or 'jpg' in content_type:
                    ext = '.jpg'
                elif 'png' in content_type:
                    ext = '.png'
                elif 'webp' in content_type:
                    ext = '.webp'
                elif 'avif' in content_type:
                    ext = '.avif'
                else:
                    ext = '.jpg'

                # 使用 UUID 增强文件名唯一性，避免快速下载时时间戳重复
                import uuid
                filename = f"product_img_{i+1}_{int(time.time())}_{uuid.uuid4().hex[:6]}{ext}"
                filepath = self.temp_dir / filename

                with open(filepath, 'wb') as f:
                    f.write(response.content)

                saved_path = filepath
                if ext in ('.avif', '.webp'):
                    try:
                        converted_name = f"product_img_{i+1}_{int(time.time())}.jpg"
                        converted_path = self.temp_dir / converted_name
                        with Image.open(saved_path) as img:
                            img_format = (img.format or '').lower()
                            if img_format in ('avif', 'webp') or ext in ('.avif', '.webp'):
                                if img.mode in ('RGBA', 'LA'):
                                    background = Image.new('RGB', img.size, (255, 255, 255))
                                    background.paste(img, mask=img.split()[-1])
                                    rgb_img = background
                                else:
                                    rgb_img = img.convert('RGB')
                                rgb_img.save(converted_path, format='JPEG', quality=92)
                                saved_path = converted_path
                    except Exception as e:
                        logger.warning(f"图片格式转换失败({ext})，保留原格式: {e}")

                local_paths.append(str(saved_path))
                logger.info(f"图片已保存: {saved_path}")

                if (i + 1) % 3 == 0:
                    self._random_delay(0.2, 0.6)

            except Exception as e:
                logger.error(f"下载图片处理逻辑异常: {e}")
                continue

        return local_paths

    def screenshot_product_images(self, product_url: str) -> List[str]:
        """
        通过截图方式获取商品图片（备用方案）

        Args:
            product_url: 商品页面URL

        Returns:
            截图文件路径列表
        """
        page = self._get_tab('product')
        local_paths = []

        try:
            page.get(product_url)
            self._random_delay(2, 3)

            # 查找图片轮播区域
            carousel = page.ele('css:[class*="carousel"]', timeout=5) or page.ele('css:[class*="swiper"]', timeout=2)

            if carousel:
                # 截取轮播区域
                filename = f"product_screenshot_{int(time.time())}.png"
                filepath = self.temp_dir / filename
                carousel.get_screenshot(path=str(filepath))
                local_paths.append(str(filepath))
                logger.info(f"已截图商品图片: {filepath}")
            else:
                # 截取整个页面顶部
                filename = f"product_full_{int(time.time())}.png"
                filepath = self.temp_dir / filename
                page.get_screenshot(path=str(filepath))
                local_paths.append(str(filepath))

        except Exception as e:
            logger.error(f"截图商品图片失败: {e}")

        return local_paths

    def cleanup_temp_images(self):
        """清理临时图片目录"""
        try:
            for file in self.temp_dir.glob('*'):
                file.unlink()
            logger.info("临时图片已清理")
        except Exception as e:
            logger.error(f"清理临时图片失败: {e}")

    # ==================== 商品发布 ====================

    def navigate_to_publish(self):
        """导航到发布页面"""
        page = self._get_tab('publish')
        if "publish" not in page.url:
            logger.info(f"正在导航到发布页面: {self.PUBLISH_URL}")
            page.get(self.PUBLISH_URL)
            self._random_delay(2, 3)

    def clear_uploaded_images(self) -> bool:
        """
        清理发布页面已上传的所有图片
        
        Returns:
            是否成功清理（或确认为空）
        """
        page = self._get_tab('publish')
        
        try:
            logger.info("开始清理已上传图片...")
            cleared_count = 0
            max_iterations = 20  # 防止死循环
            
            for iteration in range(max_iterations):
                # 多种删除按钮选择器
                remove_selectors = [
                    'css:button[class*="remove"]',
                    'css:span[class*="remove"]',
                    'css:button[aria-label*="删除"]',
                    'css:button[class*="delete"]',
                    'css:span[class*="delete"]',
                    'css:i[class*="close"]',
                ]
                
                found_remove_btn = False
                for selector in remove_selectors:
                    remove_btns = page.eles(selector, timeout=0.5)
                    if remove_btns:
                        # 只点击图片上传区域内的删除按钮
                        for btn in remove_btns:
                            # 检查是否在图片上传容器内
                            parent_text = btn.parent(5).text if btn.parent(5) else ""
                            if "图片" in parent_text or "宝贝" in parent_text or cleared_count == 0:
                                try:
                                    if btn.states.is_displayed and btn.states.is_enabled:
                                        btn.click()
                                        cleared_count += 1
                                        found_remove_btn = True
                                        self._random_delay(0.3, 0.6)
                                        # logger.info(f"已删除第 {cleared_count} 张图片")
                                        break
                                except Exception as e:
                                    continue
                    
                    if found_remove_btn:
                        break
                
                if not found_remove_btn:
                    break
            
            if cleared_count > 0:
                logger.info(f"✓ 图片清理完成，共删除 {cleared_count} 张图片")
            else:
                logger.info("✓ 确认上传区为空，无需清理")
            
            return True
            
        except Exception as e:
            logger.error(f"清理已上传图片失败: {e}")
            return False

    def clear_uploaded_images(self) -> bool:
        """
        清理已上传的图片（点击所有删除按钮）
        """
        page = self._get_tab('publish')
        try:
            # 查找所有的删除按钮
            # 通常是图片右上角的 X 号
            # 常见选择器: .close-btn, .delete-btn, 或者包含"删除"文本的元素
            
            logger.info("开始清理已上传图片...")
            
            cleaned_count = 0
            max_attempts = 20
            
            for _ in range(max_attempts):
                # 重新获取删除按钮列表（因为点击一个后DOM会变）
                close_btns = page.eles('css:div[class*="close"]', timeout=1) or \
                             page.eles('css:i[class*="close"]', timeout=1) or \
                             page.eles('css:[class*="delete"]', timeout=1) or \
                             page.eles('css:.legacy-react-root i', timeout=1) # 针对某些旧版React组件
                
                # 过滤出真正的删除按钮（通常是小的，且在图片容器内）
                real_btns = []
                for btn in close_btns:
                    if btn.states.is_displayed:
                        real_btns.append(btn)
                        
                if not real_btns:
                    break
                    
                # 点击第一个
                try:
                    real_btns[0].click()
                    cleaned_count += 1
                    self._random_delay(0.2, 0.5)
                except:
                    pass
            
            if cleaned_count > 0:
                logger.info(f"成功清理 {cleaned_count} 张已上传图片")
                self._random_delay(1, 2) # 等待UI更新
            else:
                logger.info("未发现需要清理的图片")
                
            return True
            
        except Exception as e:
            logger.warning(f"清理图片时发生非致命错误: {e}")
            return False

    def upload_images(self, image_paths: List[str]) -> bool:
        """
        上传商品图片
        
        Args:
            image_paths: 本地图片路径列表
            
        Returns:
            是否上传成功
        """
        page = self._get_tab('publish')

        try:
            # 1. 尝试寻找上传按钮（首次尝试）
            add_btn = page.ele('text:添加首图', timeout=5) or page.ele('css:[class*="upload"]', timeout=3)

            # 2. 如果找不到，刷新页面重试
            if not add_btn:
                logger.warning("未找到图片上传按钮，尝试刷新发布页并重试")
                page.refresh()
                self._random_delay(3, 5)
                
                # 刷新后必须再次清理已上传图片（防止草稿箱自动恢复）
                logger.info("页面已刷新，再次执行图片清理...")
                self.clear_uploaded_images()
                
                # 再次寻找按钮
                add_btn = page.ele('text:添加首图', timeout=5) or page.ele('css:[class*="upload"]', timeout=3)
                
                if not add_btn:
                    logger.error("刷新后仍未找到图片上传按钮")
                    return False

            # 3. 检查按钮可交互状态
            if not (add_btn.states.is_displayed and add_btn.states.is_enabled):
                logger.warning("上传按钮不可见或不可用，尝试滚动至可见区域")
                add_btn.scroll.to_view()
                self._random_delay(0.5, 1)

            valid_paths = [path for path in image_paths if path and os.path.isfile(path)]
            valid_paths = valid_paths[:9]
            if not valid_paths:
                logger.error("没有可用的本地图片路径")
                return False

            # 尝试定位 input[type="file"]
            upload_container = None
            for level in range(1, 6):
                parent = add_btn.parent(level)
                if parent:
                    candidate = parent.ele('css:input[type="file"]', timeout=0.5)
                    if candidate:
                        upload_container = parent
                        break

            file_input = None
            if upload_container:
                file_input = upload_container.ele('css:input[type="file"]', timeout=1)
            if not file_input:
                file_input = page.ele('css:input[type="file"]', timeout=1)

            # 如果没找到 input，点击按钮触发
            if not file_input:
                logger.info("未找到文件输入框，尝试点击上传按钮...")
                add_btn.click()
                self._random_delay(1, 2)
                if upload_container:
                    file_input = upload_container.ele('css:input[type="file"]', timeout=1)
                if not file_input:
                    file_input = page.ele('css:input[type="file"]', timeout=1)

            if not file_input:
                logger.warning("无法定位文件上传控件")
                return False

            try:
                file_input.input(valid_paths)
            except Exception:
                file_input.input("\n".join(valid_paths))

            # 等待上传预览出现
            upload_confirmed = False
            for _ in range(20):
                preview_images = None
                if upload_container:
                    preview_images = upload_container.eles('css:img', timeout=0.5)
                if not preview_images:
                    preview_images = page.eles('css:img[src*="alicdn"], css:img[class*="upload"]', timeout=0.5)

                if len(preview_images) >= min(1, len(valid_paths)):
                    upload_confirmed = True
                    break
                time.sleep(0.5)

            if not upload_confirmed:
                logger.warning("图片上传未确认完成（预览图未出现）")
                return False

            logger.info(f"已上传图片 {len(valid_paths)}/{len(image_paths)}")
            return True

        except Exception as e:
            logger.error(f"上传图片失败: {e}")
            return False

    def check_unsupported_category_warning(self) -> bool:
        """
        检测是否出现"网页版暂不支持发布此分类"警告
        
        Returns:
            是否检测到不支持分类的警告
        """
        page = self._get_tab('publish')

        try:
            warning_texts = [
                '网页版暂不支持发布此分类',
                '请使用闲鱼APP扫码继续发布',
                '暂不支持发布此分类'
            ]

            for warning_text in warning_texts:
                warning_elem = page.ele(f'text:{warning_text}', timeout=2)
                if warning_elem and warning_elem.states.is_displayed:
                    logger.warning(f"检测到不支持分类警告: {warning_text}")
                    return True

            return False

        except Exception as e:
            logger.warning(f"检测分类警告时出错: {e}")
            return False

    def _open_category_dropdown(self) -> bool:
        page = self._get_tab('publish')

        category_dropdown = None
        category_label = page.ele('text:分类', timeout=3) or page.ele('text:类目', timeout=2)
        if category_label:
            for level in range(1, 5):
                parent = category_label.parent(level)
                if parent:
                    dropdown = parent.ele('css:div[class*="combobox"]', timeout=1) or \
                               parent.ele('css:div[class*="select"]', timeout=1) or \
                               parent.ele('css:[role="combobox"]', timeout=1)
                    if dropdown:
                        category_dropdown = dropdown
                        logger.info(f"通过父级容器找到分类下拉框 (level={level})")
                        break

        if not category_dropdown:
            all_comboboxes = page.eles('css:div[class*="combobox"]', timeout=2)
            for cb in all_comboboxes:
                parent_text = cb.parent(2).text if cb.parent(2) else ""
                if '分类' in parent_text or '类目' in parent_text:
                    category_dropdown = cb
                    logger.info("通过 combobox class 找到分类下拉框")
                    break

        if category_dropdown:
            category_dropdown.click()
            self._random_delay(0.8, 1.2)
            logger.info("已点击分类下拉框")
            return True

        logger.warning("未找到分类下拉框，尝试直接搜索分类选项")
        return False

    def _get_category_options(self):
        page = self._get_tab('publish')
        dropdown_panels = page.eles('css:div[class*="dropdown"], div[class*="popup"], ul[class*="menu"], div[class*="menu"]', timeout=2)
        option_texts = []
        options = []
        option_selectors = 'css:[role="option"], li, div[class*="option"], div[class*="menu-item"]'

        for panel in dropdown_panels:
            try:
                panel_options = panel.eles(option_selectors, timeout=1)
                for opt in panel_options:
                    text = (opt.text or '').strip()
                    if not text:
                        continue
                    if '\n' in text or len(text) > 30:
                        continue
                    if text not in option_texts:
                        option_texts.append(text)
                        options.append(opt)
            except Exception:
                continue

        if not options:
            try:
                panel_options = page.eles(option_selectors, timeout=1)
                for opt in panel_options:
                    text = (opt.text or '').strip()
                    if not text:
                        continue
                    if '\n' in text or len(text) > 30:
                        continue
                    if text not in option_texts:
                        option_texts.append(text)
                        options.append(opt)
            except Exception:
                pass

        return options

    def select_from_allowed_categories(self, allowed_categories: Optional[List[str]] = None) -> bool:
        page = self._get_tab('publish')
        allowed_list = allowed_categories or self.ALLOWED_CATEGORIES

        try:
            self._open_category_dropdown()
            options = self._get_category_options()
            if not options:
                logger.warning("未获取到类目选项，无法从允许列表选择")
                return False

            option_text_map = {((opt.text or '').strip()): opt for opt in options}
            for allowed in allowed_list:
                opt = option_text_map.get(allowed)
                if not opt:
                    continue
                try:
                    opt.click()
                    logger.info(f"已选择允许类目: {allowed}")
                    self._random_delay(0.5, 1)
                    new_category = self.get_current_recognized_category()
                    normalized_new = (new_category or '').replace('\n', '').strip()
                    if not normalized_new or allowed in normalized_new:
                        return True
                except Exception:
                    continue

            logger.warning(f"允许列表类目未命中下拉框: {allowed_list}")
            return False

        except Exception as e:
            logger.error(f"从允许类目列表选择失败: {e}")
            return False

    def get_current_recognized_category(self) -> str:
        """
        获取智能识别的当前分类名称
        
        Returns:
            当前识别的分类名称，如果未识别到返回空字符串
        """
        page = self._get_tab('publish')

        try:
            # 方式1：通过"分类"标签查找关联的值显示区域
            category_label = page.ele('text:分类', timeout=2) or page.ele('text:类目', timeout=2)
            if category_label:
                # 查找同级的值显示元素
                parent = category_label.parent(2)
                if parent:
                    # 查找包含分类值的元素（通常是combobox的子元素）
                    value_elem = parent.ele('css:div[class*="value"]', timeout=1) or \
                                 parent.ele('css:span[class*="value"]', timeout=1)
                    if value_elem:
                        category_text = value_elem.text.strip()
                        if category_text and category_text not in ['请选择', '选择', '']:
                            logger.info(f"检测到智能识别分类: {category_text}")
                            return category_text

            # 方式2：直接在所有combobox中查找第一个有值的
            all_comboboxes = page.eles('css:div[class*="combobox"]', timeout=2)
            for cb in all_comboboxes:
                # 获取combobox内的文本，但排除子元素
                cb_text = cb.text.strip()
                if cb_text and '分类' in cb.parent(2).text if cb.parent(2) else '':
                    # 尝试获取combobox内第一个非"请选择"的文本元素
                    first_line = cb_text.split('\n')[0] if '\n' in cb_text else cb_text
                    if first_line and first_line not in ['请选择', '选择', '', '分类']:
                        logger.info(f"检测到智能识别分类: {first_line}")
                        return first_line

            # 方式3：检查是否出现不支持分类的警告，提取警告中的分类名
            warning_texts = [
                '网页版暂不支持发布此分类',
                '暂不支持发布此分类'
            ]
            for warning_text in warning_texts:
                warning_elem = page.ele(f'text:{warning_text}', timeout=1)
                if warning_elem:
                    # 查找警告附近的分类名称
                    # 通常在警告附近会有显示当前分类的元素
                    nearby_text = warning_elem.parent(2).text if warning_elem.parent(2) else ''
                    # 提取可能的分类名（排除常见词）
                    import re
                    # 查找中文字符组合
                    categories = re.findall(r'[\u4e00-\u9fa5]{2,6}', nearby_text)
                    for cat in categories:
                        if cat not in ['网页版暂不支持', '发布此分类', '闲鱼APP', '扫码继续']:
                            logger.info(f"从警告提取分类: {cat}")
                            return cat

            return ""

        except Exception as e:
            logger.warning(f"获取智能识别分类失败: {e}")
            return ""

    def fill_description(self, description: str) -> bool:
        """
        填写商品描述（深度优化版：三段式写入 + 强校验）
        按照用户指令严格实现的健壮版本
        """
        page = self._get_tab('publish')
        
        try:
            # 1. 扩大选择器范围，锁定真正的描述编辑区
            desc_input_selectors = [
                'css:div[contenteditable="true"]',
                'css:div[role="textbox"]',
                'css:textarea[class*="desc"]',
                'css:textarea',
                'css:div[class*="editor"]',
                'css:.editor--MtHPS94K',
            ]

            desc_input = None
            for selector in desc_input_selectors:
                desc_input = page.ele(selector, timeout=2)
                if desc_input:
                    logger.info(f"找到描述输入框: {selector}")
                    break

            if not desc_input:
                desc_input = page.ele('text:描述一下宝贝', timeout=3)
                if desc_input:
                     logger.info("通过文本找到描述输入框")

            if not desc_input:
                logger.error("❌ 未找到描述输入框，填写失败")
                return False

            # 点击聚焦
            desc_input.click()
            self._random_delay(0.5, 1.0)
            
            # 定义写入策略工具
            import platform
            from DrissionPage.common import Keys
            is_mac = platform.system() == 'Darwin'
            cmd_key = Keys.COMMAND if is_mac else Keys.CTRL

            def verify_content(element, min_len=10) -> bool:
                """校验内容长度"""
                try:
                    tag = element.tag
                    content = ""
                    if tag in ['textarea', 'input']:
                        content = element.value
                    else:
                        # contenteditable div
                        content = element.text # 获取可见文本
                        if not content:
                            # 尝试获取 innerText
                            content = element.property('innerText')
                    
                    content = content.strip() if content else ""
                    # logger.info(f"当前内容长度: {len(content)}")
                    return len(content) >= min_len
                except Exception as e:
                    logger.warning(f"校验异常: {e}")
                    return False

            # 策略 A: 模拟键盘输入 (Actions)
            def strategy_a(element, text):
                logger.info("尝试策略 A: 模拟键盘输入...")
                # 全选 + 删除
                page.actions.key_down(cmd_key).type('a').key_up(cmd_key).type(Keys.DELETE)
                self._random_delay(0.2, 0.4)
                # 输入文本 (只取前 1500 字，防止过长)
                # 注意：如果文本包含大量 emoji 或特殊字符，type 可能会慢或出错，但这是最拟真的方式
                page.actions.type(text)
                return True

            # 策略 B: 元素方法 input (DrissionPage封装)
            def strategy_b(element, text):
                logger.info("尝试策略 B: element.input()...")
                element.clear()
                element.input(text)
                return True

            # 策略 C: JS 直接赋值
            def strategy_c(element, text):
                logger.info("尝试策略 C: JS innerText/value 赋值...")
                tag = element.tag
                safe_text = text.replace('`', '\\`').replace('$', '\\$')
                if tag in ['textarea', 'input']:
                    page.run_js(f'arguments[0].value = `{safe_text}`;', element)
                else:
                    page.run_js(f'arguments[0].innerText = `{safe_text}`;', element)
                return True

            # 执行策略循环
            strategies = [strategy_a, strategy_b, strategy_c]
            success = False
            
            # 描述长度限制
            safe_description = description[:1500]
            
            for i, strategy in enumerate(strategies):
                try:
                    strategy(desc_input, safe_description)
                    self._random_delay(0.5, 1.0)
                    
                    # 立即校验 (用户建议长度 < 20 视为失败，这里暂设为 5 以防短描述，用户说 "只要长度 < 20 视为失败")
                    # 我们遵循用户指令: min_len=20 (如果描述本身小于20怎么办？应该取 min(len(desc), 20))
                    target_min_len = min(len(safe_description), 20)
                    # 防止 0，至少要大于0
                    target_min_len = max(target_min_len, 1)
                    
                    if verify_content(desc_input, min_len=target_min_len):
                        logger.info(f"✓ 策略 {chr(65+i)} 写入校验通过")
                        success = True
                        break
                    else:
                        logger.warning(f"策略 {chr(65+i)} 写入后校验失败（内容长度不足），尝试下一策略")
                except Exception as e:
                    logger.warning(f"策略 {chr(65+i)} 执行异常: {e}")
            
            if not success:
                logger.error("❌ 所有写入策略均失败，终止发布")
                return False

            # 4. 触发事件 (Input + Change)
            try:
                page.run_js('arguments[0].dispatchEvent(new Event("input", { bubbles: true }));', desc_input)
                page.run_js('arguments[0].dispatchEvent(new Event("change", { bubbles: true }));', desc_input)
                # logger.info("已触发 input/change 事件")
            except Exception as e:
                logger.warning(f"触发事件失败: {e}")

            # 最终检查
            self._random_delay(0.5, 1.0)
            target_min_len = min(len(safe_description), 20)
            if not verify_content(desc_input, min_len=max(target_min_len, 1)):
                logger.error("❌ 最终校验失败")
                return False
                
            logger.info("✓ 描述填写最终确认成功")
            
            # 等待智能分类识别
            self._random_delay(1, 2)
            if self.check_unsupported_category_warning():
                logger.warning("智能识别的分类不受支持，将在选择分类步骤中修正")
            
            return True

        except Exception as e:
            logger.error(f"填写描述异常: {e}")
            return False

    def _handle_category_selection(self, preferred_category: str = None) -> bool:
        """
        处理分类选择（严格遵循用户优先级）
        优先级：其他技能服务 > 文章/软文写作服务 > 其他闲置 > 第一个
        """
        page = self._get_tab('publish')
        try:
            # 1. 检测是否需要修正（如显示“数据库服务”或有警告）
            need_correction = False
            
            # 检测“数据库服务”标签
            db_xpath = self.USER_XPATHS['publish']['category_label_db']
            if page.ele(f'xpath:{db_xpath}', timeout=1):
                logger.info("检测到默认分类为'数据库服务'，触发修正")
                need_correction = True
            
            # 检测警告
            warning_xpath = self.USER_XPATHS['publish']['category_warning']
            if page.ele(f'xpath:{warning_xpath}', timeout=1):
                logger.info("检测到分类不支持警告，触发修正")
                need_correction = True

            # 打开分类下拉：优先点当前分类值(如"数据库服务")，再退回"分类"标签
            # 不再依赖绝对 XPath(闲鱼改版后已失效)，改用文本定位
            opener = (page.ele('text:数据库服务', timeout=1)
                      or page.ele('text:请选择', timeout=1)
                      or page.ele('text:分类', timeout=2))
            if not opener:
                logger.warning("未找到分类下拉入口")
                return False
            opener.click()
            self._random_delay(0.6, 1.2)

            # 按优先级用文本点选目标分类(均为网页端可发布的类目)
            priority = []
            for c in [preferred_category or "其他技能服务", "其他技能服务",
                      "市场调研服务", "文章/软文写作服务", "其他服务"]:
                if c and c not in priority:
                    priority.append(c)

            for cand in priority:
                opt = page.ele(f'text:{cand}', timeout=1)
                if opt:
                    opt.click()
                    logger.info(f"✅ 已选择分类: {cand}")
                    self._random_delay(0.6, 1.0)
                    return True

            logger.warning(f"下拉里未找到目标分类，优先级={priority}")
            return False

        except Exception as e:
            logger.error(f"分类选择异常: {e}")
            return False

    def _handle_pricing_method(self) -> bool:
        """
        处理计价方式
        如果分类是“其他技能服务”，选“元/次”
        """
        page = self._get_tab('publish')
        try:
            # 计价方式("请选择计价方式")在选完分类后才渲染，重试等待再定位(旧绝对 XPath 已失效)
            trigger = None
            for _ in range(4):
                trigger = (page.ele('text:请选择计价方式', timeout=1)
                           or page.ele('text:计价方式', timeout=1))
                if trigger:
                    break
                time.sleep(1)
            if not trigger:
                logger.info("未找到计价方式选择框，跳过")
                return True

            trigger.click()
            self._random_delay(0.6, 1.2)

            # 弹出的选项里优先点"元/次"
            for cand in ["元/次", "元/单", "元/小时", "元/份"]:
                opt = page.ele(f'text:{cand}', timeout=1)
                if opt:
                    opt.click()
                    logger.info(f"✅ 已选择计价方式: {cand}")
                    self._random_delay(0.4, 0.8)
                    return True

            logger.warning("计价方式下拉里未找到可选项")
            return False
        except Exception as e:
            logger.error(f"计价方式选择异常: {e}")
            return False

    def _handle_location(self, city: str = ""):
        """地址：点开地址选择器 → 搜索大学城 → 从结果列表选含"大学"的第一个。
        查询词优先用 config.product.publish_location，否则用传入 city，再否则默认"广州大学城"。"""
        page = self._get_tab('publish')
        cfg = self.config.get('product', {})
        # 固定用配置的目标大学城，不跟对标商品的城市跑(否则会"搜成都却选广州")
        # 想换城市/具体大学城，改 config.product.publish_location 即可
        query = cfg.get('publish_location') or "广州大学城"
        try:
            # 1. 点开地址字段
            addr = page.ele('xpath://*[contains(@class,"address--")]', timeout=3)
            if not addr:
                logger.warning("未找到地址字段，跳过")
                return
            addr.click()
            self._random_delay(1, 1.5)

            # 2. 搜索框输入查询词
            search = page.ele('xpath://input[@placeholder="搜索地点"]', timeout=3)
            if not search:
                logger.warning("未找到地点搜索框，沿用默认地址")
                return
            search.clear()
            search.input(query)
            time.sleep(2)

            # 3. 输入后弹出的 list(auto-item)才是按搜索词返回的结果，从这里选
            #    (addressName-- 是默认就近列表，不跟搜索词变，之前选错就是读了它)
            time.sleep(0.5)
            autos = page.eles('xpath://*[contains(@class,"auto-item")]', timeout=4)
            target = None
            for a in autos:                       # 优先完整查询词命中
                if query in (a.text or ''):
                    target = a; break
            if not target and autos:              # 否则取第一个
                target = autos[0]

            if target:
                picked = (target.text or '')[:25]
                try:
                    target.click()
                except Exception:
                    try:
                        target.click(by_js=True)  # 元素无 rect 时用 JS 点
                    except Exception as ce:
                        logger.warning(f"点击地址项失败: {ce}")
                logger.info(f"✅ 已选择地址: {picked}")
                self._random_delay(0.6, 1.0)
            else:
                logger.warning(f"未弹出地址结果({query})，沿用默认所在地")
        except Exception as e:
            logger.warning(f"地址选择失败，沿用默认: {e}")

    def publish_product(self, product: ProductInfo) -> bool:
        """
        发布商品完整流程 (Refactored)
        """
        try:
            logger.info(f"🚀 开始发布商品: {product.title}")
            self.navigate_to_publish()
            
            # 1. 上传图片
            logger.info("步骤 1/5: 上传图片")
            if not self.upload_images(product.local_images):
                logger.error("❌ 图片上传失败")
                return False

            # 2. 填写描述
            logger.info("步骤 2/5: 填写描述")
            desc_xpath = self.USER_XPATHS['publish']['desc_input']
            # 补丁：确保使用 xpath
            page = self._get_tab('publish')
            desc_input = page.ele(f'xpath:{desc_xpath}', timeout=2)
            if desc_input:
                desc_input.clear()
                desc_input.input(product.description)
            else:
                self.fill_description(product.description)
            
            # 3. 分类与计价 (智能修正)
            logger.info("步骤 3/5: 分类与计价修正")
            self._handle_category_selection()
            self._handle_pricing_method()

            # 4. 补充价格、规格、发货
            logger.info("步骤 4/5: 补充信息")
            # 价格(稳健定位: placeholder=0.00 的 input, [0]=价格 [1]=原价 [2]=运费, 只填前两个)
            # 兜底: 对标价为 0/缺失时用配置引流默认价(config.product.default_price, 默认 9.9), 避免发 0 元被拦
            price_val = product.price if (getattr(product, 'price', 0) and product.price > 0) \
                else self.config.get('product', {}).get('default_price', 9.9)
            price_inputs = page.eles('xpath://input[@placeholder="0.00"]', timeout=2)
            if price_inputs:
                try:
                    price_inputs[0].clear(); price_inputs[0].input(str(price_val))
                    logger.info(f"✅ 已填价格: {price_val}")
                except Exception as e:
                    logger.warning(f"填价格失败: {e}")
                if len(price_inputs) > 1 and getattr(product, 'original_price', 0) and product.original_price > 0:
                    try:
                        price_inputs[1].clear(); price_inputs[1].input(str(product.original_price))
                    except Exception:
                        pass
            else:
                logger.warning("未找到价格输入框(placeholder=0.00)")
            
            # 包邮
            ship_xpath = self.USER_XPATHS['publish']['shipping_btn']
            ship_btn = page.ele(f'xpath:{ship_xpath}', timeout=1)
            if ship_btn: ship_btn.click()
            
            # 规格类型 (如果有)
            spec_xpath = self.USER_XPATHS['publish']['spec_type_btn']
            spec_btn = page.ele(f'xpath:{spec_xpath}', timeout=1)
            if spec_btn:
                spec_btn.click()
                time.sleep(0.5)
                sel_xpath = self.USER_XPATHS['publish']['spec_select_first']
                sel_btn = page.ele(f'xpath:{sel_xpath}', timeout=1)
                if sel_btn: sel_btn.click()

            # 地址(固定投放到配置的目标大学城，不用对标商品的城市)
            self._handle_location()

            # 5. 提交
            logger.info("步骤 5/5: 提交发布")
            # 提交按钮：优先 class 定位(publish-button)，回退绝对 xpath
            submit_btn = (page.ele('xpath://button[contains(@class,"publish-button")]', timeout=2)
                          or page.ele(f'xpath:{self.USER_XPATHS["publish"]["publish_submit"]}', timeout=1))

            if submit_btn:
                if 'disabled' in (submit_btn.attr('class') or '') or submit_btn.attr('disabled') is not None:
                    logger.error("❌ 发布按钮不可点击 (disabled)")
                    return False

                submit_btn.click()

                # 成功判定：发布成功后跳转到 /item 商品详情页(轮询最多 10s，避免跳转未完成误判)
                # 注意成功 URL 的 spm 参数含 "publish" 字样，不能用 "publish not in url" 判断
                success = False
                for _ in range(10):
                    time.sleep(1)
                    if 'goofish.com/item' in page.url or '/item?' in page.url or page.ele("text:发布成功", timeout=0.5):
                        success = True
                        break
                if success:
                    logger.info(f"✅ 发布提交成功: {page.url}")
                    return True
                logger.warning(f"⚠️ 页面未跳转，可能需人工介入 (当前URL: {page.url})")
                return False
            else:
                logger.error("❌ 未找到发布按钮")
                return False

        except Exception as e:
            logger.error(f"发布流程异常: {e}")
            return False

    def process_single_product(self, product_url: str) -> bool:
        """
        单商品全流程控制：提取 -> 校验 -> 发布 -> 存档 -> 清理
        """
        try:
            # 1. 指标提取与初筛
            product = self.extract_product_info(product_url)
            
            if not product:
                logger.info("⏭️ 商品被过滤或提取失败，跳过")
                self.cleanup_temp_images() # 确保清理
                return False

            # 2. 下载图片（因为extract只拿了URL）
            if product.image_urls:
                logger.info(f"正在下载 {len(product.image_urls)} 张图片...")
                product.local_images = self.download_images(product.image_urls)
            
            if not product.local_images:
                logger.error("❌ 图片下载失败，跳过")
                self.cleanup_temp_images()
                return False

            # 3. 发布
            success = self.publish_product(product)
            
            # 4. 存档 (仅成功时)
            if success:
                self._save_published_record(product.source_url, product.title)
                self._append_to_csv(product)

            # 5. 清理 (无论成功失败)
            self.cleanup_temp_images()
            return success

        except Exception as e:
            logger.error(f"单商品处理异常: {e}")
            self.cleanup_temp_images()
            return False

    def _append_to_csv(self, product: ProductInfo):
        """追加到 competitors.csv"""
        try:
            csv_file = self.published_records_file.parent / 'competitors.csv'
            exists = csv_file.exists()
            import csv
            with open(csv_file, 'a', newline='', encoding='utf-8-sig') as f:
                writer = csv.writer(f)
                if not exists:
                    writer.writerow(['Title', 'Price', 'Want', 'Exposure', 'URL', 'Time'])
                writer.writerow([
                    product.title, product.price, product.want_count, 
                    product.exposure_count, product.source_url, 
                    time.strftime("%Y-%m-%d %H:%M:%S")
                ])
        except Exception as e:
            logger.error(f"CSV写入失败: {e}")


