#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
竞品信息提取模块 (DrissionPage)

使用 2026-03-30 验证过的 DOM 选择器，不依赖 XPath。
"""

import logging
import os
import re
import time
import random
import urllib.parse
from pathlib import Path
from typing import List, Optional

import requests

from services.product_models import ProductInfo, CompetitorProductData

logger = logging.getLogger(__name__)


class ProductExtractor:
    """竞品信息提取器 (DrissionPage)"""

    # 图片下载默认目录
    DEFAULT_IMAGE_DIR = "temp_images"

    # 请求超时 (秒)
    REQUEST_TIMEOUT = 10

    def __init__(self, browser_service, config: dict):
        """
        Args:
            browser_service: 浏览器服务实例，提供 get_page() 方法
            config: 配置字典，支持 image_save_dir 等键
        """
        self.browser = browser_service
        self.config = config

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------

    def _get_page(self):
        """从 browser_service 获取 DrissionPage 页面对象"""
        return self.browser.get_page()

    @staticmethod
    def _random_delay(min_s: float = 1.0, max_s: float = 2.5) -> None:
        """随机延迟，模拟真人操作"""
        time.sleep(random.uniform(min_s, max_s))

    @staticmethod
    def _parse_price(text: str) -> Optional[float]:
        """从字符串中提取第一个价格数字（支持 ¥ / ￥ 符号）"""
        match = re.search(r'[¥￥]\s*(\d+\.?\d*)', text)
        if match:
            return float(match.group(1))
        # 兜底：直接找纯数字
        match = re.search(r'(\d+\.?\d*)', text)
        if match:
            return float(match.group(1))
        return None

    # ------------------------------------------------------------------
    # 搜索
    # ------------------------------------------------------------------

    def search_products(self, keyword: str, max_results: int = 30) -> List[str]:
        """
        搜索关键词，返回商品 URL 列表。

        策略：
        - 直接访问搜索 URL，无需操作搜索框
        - 用 tag:a href 含 /item? 收集商品链接

        Args:
            keyword: 搜索关键词
            max_results: 最多返回数量，默认 30

        Returns:
            商品 URL 列表（已去重）
        """
        page = self._get_page()
        product_urls: List[str] = []

        try:
            encoded = urllib.parse.quote(keyword)
            search_url = f"https://www.goofish.com/search?q={encoded}"
            logger.info(f"搜索关键词: {keyword}，URL: {search_url}")

            page.get(search_url)
            self._random_delay(2.5, 4.0)

            # 收集 tag:a href 含 /item? 的链接
            links = page.eles('tag:a', timeout=5)
            seen_ids: set = set()

            for link in links:
                href = link.attr('href') or ''
                if '/item?' not in href:
                    continue

                # 补全相对路径
                if href.startswith('//'):
                    href = 'https:' + href
                elif href.startswith('/'):
                    href = 'https://www.goofish.com' + href

                # 提取 id 参数去重
                id_match = re.search(r'[?&]id=(\d+)', href)
                if not id_match:
                    continue
                item_id = id_match.group(1)
                if item_id in seen_ids:
                    continue

                seen_ids.add(item_id)
                canonical_url = f"https://www.goofish.com/item?id={item_id}"
                product_urls.append(canonical_url)

                if len(product_urls) >= max_results:
                    break

            logger.info(f"共提取 {len(product_urls)} 个有效商品 URL")
            return product_urls

        except Exception as exc:
            logger.error(f"搜索商品失败: {exc}")
            return []

    # ------------------------------------------------------------------
    # 商品详情提取
    # ------------------------------------------------------------------

    def extract_product_info(self, product_url: str) -> Optional[ProductInfo]:
        """
        从商品详情页提取完整信息。

        提取顺序：
          1. 标题 (document.title 去 _闲鱼 后缀)
          2. 价格 (小刀价 / 普通价两种情况)
          3. 描述 (点击"展开"后取 css:[class*="desc"])
          4. 图片 (css:[class*="slider"] img + alicdn 过滤)
          5. 想要数 / 浏览量 (JS 正则)
          6. 发货方式 (text:包邮)
          7. 商品属性 (预计工期、售后服务、计价方式等)

        Args:
            product_url: 商品详情页 URL

        Returns:
            ProductInfo 或 None（提取失败）
        """
        page = self._get_page()

        try:
            logger.info(f"访问商品页: {product_url}")
            page.get(product_url)
            self._random_delay(2.0, 3.5)

            product = ProductInfo(source_url=product_url)

            # ── 1. 标题 ───────────────────────────────────────────────
            product.title = self._extract_title(page)
            logger.info(f"标题: {product.title!r}")

            # ── 2. 价格 ───────────────────────────────────────────────
            self._extract_price(page, product)
            logger.info(
                f"价格: current={product.current_price}, original={product.original_price}, "
                f"has_xiaodao={product.has_xiaodao}"
            )

            # ── 3. 描述 ───────────────────────────────────────────────
            product.description = self._extract_description(page)
            logger.info(f"描述长度: {len(product.description)} 字符")

            # ── 4. 图片 ───────────────────────────────────────────────
            product.image_urls = self._extract_images(page)
            logger.info(f"图片数: {len(product.image_urls)}")

            # ── 5. 想要数 / 浏览量 ────────────────────────────────────
            self._extract_metrics(page, product)
            logger.info(
                f"想要数: {product.want_count}，浏览量: {product.browse_count}"
            )

            # ── 6. 发货方式 ───────────────────────────────────────────
            product.source_shipping = self._extract_shipping(page)
            logger.info(f"发货: {product.source_shipping!r}")

            # ── 7. 商品属性 ───────────────────────────────────────────
            self._extract_attributes(page, product)
            logger.info(
                f"工期: {product.duration!r}，售后: {product.after_sales!r}，"
                f"计价: {product.pricing_method!r}"
            )

            # 兼容旧字段
            product.price = product.current_price or product.original_price

            return product

        except Exception as exc:
            logger.error(f"提取商品信息失败 ({product_url}): {exc}", exc_info=True)
            return None

    # ------------------------------------------------------------------
    # 提取子方法
    # ------------------------------------------------------------------

    def _extract_title(self, page) -> str:
        """通过 document.title 提取标题，去掉 _闲鱼 后缀"""
        try:
            raw_title: str = page.run_js('return document.title') or ''
            # 去掉 "_闲鱼" 等后缀
            title = re.sub(r'[_\-－–—]\s*闲鱼.*$', '', raw_title).strip()
            if title:
                return title
        except Exception as exc:
            logger.warning(f"JS 获取标题失败: {exc}")

        # 兜底：h1 标签
        try:
            h1 = page.ele('tag:h1', timeout=2)
            if h1:
                return h1.text.strip()
        except Exception:
            pass

        return ''

    def _extract_price(self, page, product: ProductInfo) -> None:
        """
        提取价格，填充 product.current_price / original_price / has_xiaodao。

        情况 A: 有小刀价
          - current_price: 含 "小刀价" + "¥/￥" 的元素
          - original_price: 含 "直接买" + "¥/￥" 的元素

        情况 B: 无小刀价
          - current_price: css:[class*="price-wrap"] 文本
        """
        # ── 情况 A：小刀价 ─────────────────────────────────────────────
        try:
            xiaodao_text: str = page.run_js(
                """
                var els = document.querySelectorAll('*');
                for (var i = 0; i < els.length; i++) {
                    var t = els[i].textContent || '';
                    if (t.indexOf('小刀价') !== -1 && /[¥￥]/.test(t)) {
                        return t;
                    }
                }
                return null;
                """
            )
        except Exception:
            xiaodao_text = None

        if xiaodao_text:
            price = self._parse_price(xiaodao_text)
            if price is not None:
                product.current_price = price
                product.has_xiaodao = True
                logger.debug(f"小刀价文本: {xiaodao_text!r} → {price}")

                # 直接买价格（原价）- 只匹配无子元素的最精确元素
                try:
                    direct_text: str = page.run_js(
                        """
                        var els = document.querySelectorAll('*');
                        for (var i = 0; i < els.length; i++) {
                            var t = (els[i].textContent || '').trim();
                            if (t.indexOf('直接买') !== -1 && /[¥￥]/.test(t)
                                && els[i].children.length === 0 && t.length < 30) {
                                return t;
                            }
                        }
                        return null;
                        """
                    )
                except Exception:
                    direct_text = None

                if direct_text:
                    orig = self._parse_price(direct_text)
                    if orig is not None:
                        product.original_price = orig
                        logger.debug(f"直接买价格: {orig}")
                return

        # ── 情况 B：普通价 ─────────────────────────────────────────────
        try:
            price_wrap = page.ele('css:[class*="price-wrap"]', timeout=3)
            if price_wrap:
                price_text = price_wrap.text.strip()
                price = self._parse_price(price_text)
                if price is not None:
                    product.current_price = price
                    logger.debug(f"price-wrap 价格: {price}")
                    return
        except Exception as exc:
            logger.warning(f"price-wrap 提取失败: {exc}")

        # 兜底：JS 全局搜索第一个价格元素
        try:
            fallback_text: str = page.run_js(
                "var els = document.querySelectorAll('*');"
                "for (var i = 0; i < els.length; i++) {"
                "    var t = (els[i].textContent || '').trim();"
                r"    if (/^[¥￥]\s*\d+/.test(t)) {"
                "        return t;"
                "    }"
                "}"
                "return null;"
            )
            if fallback_text:
                price = self._parse_price(fallback_text)
                if price is not None:
                    product.current_price = price
                    logger.debug(f"JS 兜底价格: {price}")
        except Exception as exc:
            logger.warning(f"JS 兜底价格提取失败: {exc}")

    def _extract_description(self, page) -> str:
        """
        提取商品描述。

        步骤：
          1. 尝试点击 text=展开 按钮
          2. 取 css:[class*="desc"] 完整文本
        """
        # 点击"展开"
        try:
            expand_btn = page.ele('text:展开', timeout=2)
            if expand_btn:
                expand_btn.click()
                self._random_delay(0.5, 1.0)
                logger.debug("已点击展开按钮")
        except Exception:
            pass

        # 取描述文本
        try:
            desc_elem = page.ele('css:[class*="desc"]', timeout=3)
            if desc_elem:
                text = desc_elem.text.strip()
                if text:
                    return text
        except Exception as exc:
            logger.warning(f"desc 选择器提取失败: {exc}")

        # 兜底：多个 desc 元素取最长
        try:
            desc_elems = page.eles('css:[class*="desc"]', timeout=3)
            if desc_elems:
                texts = [e.text.strip() for e in desc_elems if e.text.strip()]
                if texts:
                    return max(texts, key=len)
        except Exception as exc:
            logger.warning(f"多 desc 元素提取失败: {exc}")

        return ''

    def _extract_images(self, page) -> List[str]:
        """
        提取商品图片 URL。

        策略：
          1. 取 css:[class*="slider"] img
          2. 过滤 src 含 alicdn.com 且 naturalWidth > 200
          3. 兜底：JS 全局扫描 alicdn.com img
        """
        image_urls: List[str] = []

        try:
            # 先滚动页面让图片懒加载
            page.run_js('window.scrollBy(0, 400)')
            self._random_delay(0.8, 1.5)

            slider_imgs = page.eles('css:[class*="slider"] img', timeout=4)
            logger.debug(f"slider 区域找到 {len(slider_imgs)} 张 img")

            seen: set = set()
            for img in slider_imgs:
                src = img.attr('src') or img.attr('data-src') or ''
                if not src:
                    continue
                if src.startswith('//'):
                    src = 'https:' + src
                if 'alicdn.com' not in src:
                    continue
                if src in seen:
                    continue
                seen.add(src)
                image_urls.append(src)

        except Exception as exc:
            logger.warning(f"slider 图片提取失败: {exc}")

        # 兜底：JS 全局扫描 naturalWidth > 200 的 alicdn 图片
        if not image_urls:
            try:
                js_urls: list = page.run_js(
                    """
                    var imgs = document.querySelectorAll('img');
                    var result = [];
                    var seen = {};
                    for (var i = 0; i < imgs.length; i++) {
                        var src = imgs[i].src || imgs[i].getAttribute('data-src') || '';
                        if (src.indexOf('alicdn.com') === -1) continue;
                        if (imgs[i].naturalWidth <= 200) continue;
                        if (seen[src]) continue;
                        seen[src] = true;
                        result.push(src);
                    }
                    return result;
                    """
                ) or []
                for url in js_urls:
                    if isinstance(url, str) and url not in image_urls:
                        image_urls.append(url)
                logger.debug(f"JS 兜底找到 {len(js_urls)} 张图片")
            except Exception as exc:
                logger.warning(f"JS 兜底图片提取失败: {exc}")

        return image_urls

    def _extract_metrics(self, page, product: ProductInfo) -> None:
        """
        提取想要数和浏览量。

        - 想要数: 文本匹配 /^[0-9]+人想要$/
        - 浏览量: 文本匹配 /^[0-9]+浏览$/
        - 兜底: JS 扫描页面文本
        """
        try:
            metrics_text: str = page.run_js(
                """
                var want = 0, browse = 0;
                var all = document.querySelectorAll('*');
                for (var i = 0; i < all.length; i++) {
                    if (all[i].children.length > 0) continue;
                    var t = all[i].textContent.trim();
                    if (!t) continue;
                    var m1 = t.match(/^(\\d+)人想要$/);
                    if (m1) want = parseInt(m1[1]);
                    var m2 = t.match(/^(\\d+)浏览$/);
                    if (m2) browse = parseInt(m2[1]);
                }
                return JSON.stringify({want: want, browse: browse});
                """
            ) or '{}'
            data = __import__('json').loads(metrics_text)
            product.want_count = int(data.get('want', 0))
            product.browse_count = int(data.get('browse', 0))

            if product.want_count or product.browse_count:
                return

        except Exception as exc:
            logger.warning(f"JS 提取指标失败: {exc}")

        # 兜底：全页面文本正则
        try:
            body_text: str = page.run_js('return document.body.innerText') or ''
            want_match = re.search(r'(\d+)\s*人想要', body_text)
            if want_match:
                product.want_count = int(want_match.group(1))
            browse_match = re.search(r'(\d+)\s*浏览', body_text)
            if browse_match:
                product.browse_count = int(browse_match.group(1))
        except Exception as exc:
            logger.warning(f"正则兜底指标提取失败: {exc}")

    def _extract_shipping(self, page) -> str:
        """
        检查是否包邮。

        Returns:
            "包邮" 或 ""
        """
        try:
            elem = page.ele('text:包邮', timeout=2)
            if elem:
                return '包邮'
        except Exception:
            pass
        return ''

    def _extract_attributes(self, page, product: ProductInfo) -> None:
        """
        提取商品属性：预计工期、售后服务、计价方式、数据库系统等。

        策略：JS 扫描所有叶子节点文本，匹配固定前缀。
        """
        attr_map = {
            '预计工期：': 'duration',
            '售后服务：': 'after_sales',
            '计价方式：': 'pricing_method',
        }

        try:
            attrs_json: str = page.run_js(
                r"""
                var prefixes = ['预计工期：', '售后服务：', '计价方式：', '数据库系统：'];
                var result = {};
                var all = document.querySelectorAll('*');
                for (var i = 0; i < all.length; i++) {
                    if (all[i].children.length > 0) continue;
                    var t = (all[i].textContent || '').trim();
                    for (var j = 0; j < prefixes.length; j++) {
                        if (t.startsWith(prefixes[j]) && t.length < 60) {
                            if (!result[prefixes[j]]) {
                                result[prefixes[j]] = t.replace(prefixes[j], '').trim();
                            }
                        }
                    }
                }
                return JSON.stringify(result);
                """
            ) or '{}'
            import json
            attrs = json.loads(attrs_json)
        except Exception as exc:
            logger.warning(f"属性提取失败: {exc}")
            return

        for prefix, field_name in attr_map.items():
            value = attrs.get(prefix, '')
            if value:
                setattr(product, field_name, value)
                logger.debug(f"属性 {prefix} → {value!r}")

    # ------------------------------------------------------------------
    # 图片下载
    # ------------------------------------------------------------------

    def download_images(
        self, image_urls: List[str], save_dir: str = None
    ) -> List[str]:
        """
        下载图片到本地，返回本地文件路径列表。

        - 自动创建 temp_images/ 目录（或指定目录）
        - 支持 alicdn.com 图片 URL
        - 将 avif / webp 转换为 jpg（需要 Pillow）

        Args:
            image_urls: 图片 URL 列表
            save_dir: 保存目录，默认使用 config['image_save_dir'] 或 temp_images/

        Returns:
            本地图片路径列表（下载成功的）
        """
        if not save_dir:
            save_dir = self.config.get('image_save_dir', self.DEFAULT_IMAGE_DIR)

        save_path = Path(save_dir)
        save_path.mkdir(parents=True, exist_ok=True)
        logger.info(f"图片保存目录: {save_path.resolve()}")

        local_paths: List[str] = []

        for idx, url in enumerate(image_urls):
            try:
                local_path = self._download_single_image(url, save_path, idx)
                if local_path:
                    local_paths.append(local_path)
            except Exception as exc:
                logger.warning(f"下载图片失败 ({url[:60]}...): {exc}")

        logger.info(f"成功下载 {len(local_paths)}/{len(image_urls)} 张图片")
        return local_paths

    def _download_single_image(
        self, url: str, save_dir: Path, index: int
    ) -> Optional[str]:
        """
        下载单张图片，返回本地路径。

        - avif / webp 自动转换为 jpg（需要 Pillow）
        - 其他格式保持原始扩展名

        Args:
            url: 图片 URL
            save_dir: 保存目录 Path 对象
            index: 序号（用于文件命名）

        Returns:
            本地文件路径字符串，或 None（失败）
        """
        headers = {
            'User-Agent': (
                'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                'AppleWebKit/537.36 (KHTML, like Gecko) '
                'Chrome/120.0.0.0 Safari/537.36'
            ),
            'Referer': 'https://www.goofish.com/',
        }

        resp = requests.get(url, headers=headers, timeout=self.REQUEST_TIMEOUT)
        resp.raise_for_status()

        content_type = resp.headers.get('Content-Type', '')
        raw_ext = self._guess_extension(url, content_type)

        if raw_ext in ('.avif', '.webp'):
            local_path = self._save_as_jpg(resp.content, save_dir, index, raw_ext)
        else:
            ext = raw_ext or '.jpg'
            filename = f"img_{index:03d}{ext}"
            local_path = str(save_dir / filename)
            with open(local_path, 'wb') as fp:
                fp.write(resp.content)

        logger.debug(f"已下载: {local_path}")
        return local_path

    @staticmethod
    def _guess_extension(url: str, content_type: str) -> str:
        """根据 URL 和 Content-Type 猜测文件扩展名"""
        ext_map = {
            'image/jpeg': '.jpg',
            'image/jpg': '.jpg',
            'image/png': '.png',
            'image/gif': '.gif',
            'image/webp': '.webp',
            'image/avif': '.avif',
        }
        # Content-Type 优先
        for mime, ext in ext_map.items():
            if mime in content_type.lower():
                return ext
        # 从 URL 路径解析
        path = urllib.parse.urlparse(url).path
        _, suffix = os.path.splitext(path)
        return suffix.lower() if suffix else '.jpg'

    @staticmethod
    def _save_as_jpg(
        raw_bytes: bytes, save_dir: Path, index: int, original_ext: str
    ) -> str:
        """
        将 avif / webp 字节流转换为 jpg 并保存。

        需要 Pillow。如果 Pillow 不可用则直接以原格式保存。

        Args:
            raw_bytes: 原始图片字节
            save_dir: 保存目录
            index: 序号
            original_ext: 原始扩展名 (.avif / .webp)

        Returns:
            本地文件路径
        """
        try:
            from PIL import Image
            import io

            img = Image.open(io.BytesIO(raw_bytes)).convert('RGB')
            filename = f"img_{index:03d}.jpg"
            local_path = str(save_dir / filename)
            img.save(local_path, 'JPEG', quality=90)
            logger.debug(f"已转换 {original_ext} → jpg: {local_path}")
            return local_path

        except ImportError:
            logger.warning(
                "Pillow 未安装，无法转换 avif/webp，以原格式保存。"
                "安装: pip install Pillow"
            )
        except Exception as exc:
            logger.warning(f"avif/webp 转换失败: {exc}")

        # 降级：直接以原格式保存
        filename = f"img_{index:03d}{original_ext}"
        local_path = str(save_dir / filename)
        with open(local_path, 'wb') as fp:
            fp.write(raw_bytes)
        return local_path
