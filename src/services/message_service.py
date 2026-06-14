#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
消息服务
负责消息轮询、读取和发送
基于闲鱼页面 DOM 结构分析 (2026-01-11)
"""

import json
import logging
import time
import random
from pathlib import Path
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)


class MessageService:
    """消息服务"""

    def __init__(self, browser_service, config: dict, tab_manager=None):
        self.browser = browser_service
        self.config = config
        self.tab_manager = tab_manager
        self.processed_path = Path(__file__).parent.parent.parent / 'data' / 'processed_msgs.json'
        self.processed_ids = self._load_processed_ids()

    def _get_tab(self):
        """获取消息页面的 Tab 对象"""
        if self.tab_manager:
            return self.tab_manager.get_message_tab() or self.browser.get_page()
        return self.browser.get_page()

    def _load_processed_ids(self) -> dict:
        """加载已处理的消息ID"""
        if self.processed_path.exists():
            with open(self.processed_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                # 兼容旧版本（List）
                if isinstance(data, list):
                    return {msg_id: 0 for msg_id in data}
                return data
        return {}

    def _save_processed_ids(self):
        """保存已处理的消息ID"""
        self.processed_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.processed_path, 'w', encoding='utf-8') as f:
            json.dump(self.processed_ids, f)

    def _random_delay(self, min_sec: float = 0.5, max_sec: float = 1.5):
        """添加随机延时，模拟真实用户"""
        time.sleep(random.uniform(min_sec, max_sec))

    def get_contact_list(self) -> List[Dict]:
        """获取联系人/消息列表

        基于 2026-03-29 DOM 验证:
        - 侧边栏: <aside> (role=complementary)
        - 每个对话: 嵌套 div, 包含 img(头像) + div(名字/消息/时间)
        - 未读标记: <sup> 元素包含数字
        """
        page = self._get_tab()
        contacts = []
        seen_names = set()

        try:
            # 定位侧边栏 (aside 元素)
            sidebar = page.ele('tag:aside', timeout=5)
            if not sidebar:
                sidebar = page.ele('css:[role="complementary"]', timeout=2)

            if not sidebar:
                logger.warning("未找到消息侧边栏")
                return contacts

            # 侧边栏内所有 img 元素对应头像，其父级容器就是对话项
            # 每个对话项结构: div > (div > img + div(name/msg/time)) + img(标记)
            # 通过文本内容识别对话项
            full_text = sidebar.text or ''
            lines = [l.strip() for l in full_text.split('\n') if l.strip()]

            # 获取侧边栏下所有可点击的子容器
            # 对话列表在侧边栏的第二层嵌套 div 中
            all_divs = sidebar.eles('tag:div', timeout=3)

            # 用另一种策略: 找到所有包含头像 img 的容器
            avatar_imgs = sidebar.eles('tag:img', timeout=2)

            # 收集对话容器 (包含头像+名字+消息预览的容器)
            contact_containers = []
            for img in avatar_imgs:
                try:
                    # 向上找到对话容器 (通常是 img 的祖父元素)
                    parent = img.parent()
                    if not parent:
                        continue
                    grandparent = parent.parent()
                    if not grandparent:
                        continue

                    gp_text = grandparent.text or ''
                    gp_lines = [l.strip() for l in gp_text.split('\n') if l.strip()]

                    # 有效对话至少有名字和消息预览 (2行+)
                    if len(gp_lines) >= 2 and grandparent not in contact_containers:
                        contact_containers.append(grandparent)
                except Exception:
                    continue

            # 去重: 可能有重复的容器
            unique_containers = []
            seen_texts = set()
            for container in contact_containers:
                text_key = (container.text or '')[:50]
                if text_key and text_key not in seen_texts:
                    seen_texts.add(text_key)
                    unique_containers.append(container)

            logger.debug(f"找到 {len(unique_containers)} 个候选对话项")

            for item in unique_containers:
                contact = self._parse_contact_item(item)
                if contact:
                    name = contact.get('name', '')
                    if name and name not in seen_names:
                        seen_names.add(name)
                        contacts.append(contact)
                        if contact.get('has_unread'):
                            logger.info(f"🔴 发现未读联系人: {name}")

            unread_count = sum(1 for c in contacts if c.get('has_unread', False))
            logger.info(f"✅ 获取到 {len(contacts)} 个联系人（{unread_count} 个未读）")

        except Exception as e:
            logger.error(f"获取联系人列表失败: {e}")

        return contacts

    def _parse_contact_item(self, container) -> Optional[Dict]:
        """解析单个联系人项

        2026-03-29 DOM 结构:
        对话项内文本按行: [名字, (交易状态), 最后消息, 时间]
        """
        try:
            full_text = container.text or ''
            lines = [l.strip() for l in full_text.split('\n') if l.strip()]
            if not lines:
                return None

            name = lines[0]

            # 过滤系统通知
            system_keywords = ['通知消息', '闲小蜜', '系统消息', '交易提醒', '官方通知']
            if any(keyword in name for keyword in system_keywords):
                logger.debug(f"跳过系统账号: {name}")
                return None

            # 过滤纯数字名称
            if name.isdigit() and len(name) <= 8:
                return None

            # 检测未读
            has_unread = self._check_unread(container)

            return {
                'element': container,
                'name': name,
                'text_content': full_text,
                'has_unread': has_unread
            }
        except Exception:
            return None

    def _check_unread(self, container) -> bool:
        """检测未读消息

        2026-03-29 DOM: 未读标记用 <sup> 元素，内含数字
        """
        try:
            # 当前页面用 sup 元素显示未读数
            sup = container.ele('tag:sup', timeout=0.3)
            if sup:
                sup_text = sup.text or ''
                if sup_text.strip().isdigit() and int(sup_text.strip()) > 0:
                    logger.info(f"✅ 检测到未读: {sup_text}")
                    return True

            # 备选: span badge
            badge = container.ele('css:span[class*="badge"]', timeout=0.2)
            if badge:
                badge_text = badge.text or ''
                if badge_text.isdigit() and int(badge_text) > 0:
                    return True

            return False
        except Exception:
            return False

    def _refetch_contact_element(self, contact_name: str):
        """Phase 2: 根据联系人名字重新在当前 DOM 中查找元素，防止 Stale"""
        page = self._get_tab()

        # XPath: 查找包含该联系人名字的 conversation-item
        xpath_selectors = [
            f'xpath://div[contains(@class, "conversation-item") and .//text()="{contact_name}"]',
            f'xpath://div[contains(@class, "conversation-item") and contains(., "{contact_name}")]',
            f'xpath://div[contains(@class, "session-item") and contains(., "{contact_name}")]',
            f'xpath://div[contains(@class, "chat-item") and contains(., "{contact_name}")]',
        ]

        for xpath in xpath_selectors:
            try:
                elem = page.ele(xpath, timeout=1)
                if elem:
                    logger.debug(f"✅ 重新获取元素成功: {contact_name} (xpath: {xpath[:50]}...)")
                    return elem
            except:
                continue

        # CSS fallback: 遍历所有 conversation-item 找到名字匹配的
        try:
            items = page.eles('css:div[class*="conversation-item"]', timeout=2)
            for item in items:
                item_text = item.text or ''
                if contact_name in item_text:
                    logger.debug(f"✅ 通过遍历重新获取元素成功: {contact_name}")
                    return item
        except:
            pass

        return None

    def _scroll_to_find_contact(self, contact_name: str, max_attempts: int = 5):
        """Phase 2: 如果找不到元素则滚动查找"""
        page = self._get_tab()

        # 先获取滚动容器
        scroll_container = None
        for selector in ['css:div[class*="conversation-list"]', 'css:aside']:
            scroll_container = page.ele(selector, timeout=1)
            if scroll_container:
                break

        if not scroll_container:
            return None

        # 先滚动到顶部
        try:
            scroll_container.run_js('this.scrollTop = 0;')
            self._random_delay(0.3, 0.5)
        except:
            pass

        for attempt in range(max_attempts):
            # 尝试查找元素
            elem = self._refetch_contact_element(contact_name)
            if elem:
                return elem

            # 继续向下滚动
            try:
                old_scroll_top = scroll_container.run_js('return this.scrollTop;')
                scroll_container.run_js('this.scrollTop += 500;')
                self._random_delay(0.5, 0.8)
                new_scroll_top = scroll_container.run_js('return this.scrollTop;')

                if old_scroll_top == new_scroll_top:
                    logger.debug("已滚动到底部，仍未找到联系人")
                    break
            except:
                break

        return None

    def click_contact(self, contact: Dict) -> bool:
        """点击进入某个联系人的聊天

        Phase 2 修复：
        1. 实时重获取元素防止 Stale
        2. 如果找不到则滚动查找
        3. 强力点击（使用JS点击）
        4. DOM验证（检测聊天窗口是否打开）
        5. 如果验证失败则重试点击头像
        """
        page = self._get_tab()
        contact_name = contact.get('name', '未知')

        try:
            # Phase 2 Step 1: 重新查找元素防止 Stale
            logger.debug(f"准备点击联系人: {contact_name}")
            element = self._refetch_contact_element(contact_name)

            # Phase 2 Step 2: 如果找不到则滚动查找
            if not element:
                logger.debug(f"未直接找到元素，尝试滚动查找: {contact_name}")
                element = self._scroll_to_find_contact(contact_name)

            if not element:
                # 最后尝试使用缓存的 element（可能已 stale）
                element = contact.get('element')
                if not element:
                    logger.error(f"联系人 {contact_name} 没有关联的元素，且无法重新获取")
                    return False
                logger.warning(f"使用缓存元素（可能已过期）: {contact_name}")

            # 滚动元素到可见区域
            try:
                element.run_js('this.scrollIntoView({block: "center"});')
            except:
                pass

            self._random_delay(0.3, 0.5)

            # Phase 2 Step 3: 强力点击（优先使用 JS 点击）
            click_success = False
            max_click_retries = 2

            for retry in range(max_click_retries):
                # 每次重试前重新获取元素
                if retry > 0:
                    logger.debug(f"第 {retry + 1} 次重试点击...")
                    element = self._refetch_contact_element(contact_name)
                    if not element:
                        continue

                click_methods = [
                    ("JS强制点击", lambda e: page.run_js('arguments[0].click();', e)),
                    ("普通点击", lambda e: e.click()),
                    ("JS点击(by_js)", lambda e: e.click(by_js=True) if hasattr(e, 'click') else None),
                ]

                for method_name, click_fn in click_methods:
                    try:
                        click_fn(element)
                        logger.debug(f"  尝试 {method_name}...")
                        self._random_delay(0.8, 1.2)

                        # Phase 2 Step 4: DOM验证（检测聊天窗口是否打开）
                        if self._verify_chat_opened(contact_name):
                            logger.info(f"✅ 成功进入聊天: {contact_name} (方法: {method_name})")
                            click_success = True
                            break
                        else:
                            logger.debug(f"  {method_name} 点击后未进入聊天，尝试下一个方法")
                    except Exception as e:
                        logger.debug(f"  {method_name} 失败: {e}")
                        continue

                if click_success:
                    break

                # Phase 2 Step 5: 如果验证失败则重试点击头像
                if not click_success:
                    logger.warning(f"常规点击方法均失败，尝试点击子元素...")
                    sub_element_selectors = [
                        'css:img',           # 头像（优先）
                        'css:[class*="avatar"]',
                        'css:[class*="name"]',
                        'css:[class*="nick"]',
                        'css:span',
                    ]

                    # 重新获取元素
                    element = self._refetch_contact_element(contact_name)
                    if not element:
                        continue

                    for selector in sub_element_selectors:
                        try:
                            sub_elem = element.ele(selector, timeout=0.3)
                            if sub_elem:
                                # 使用 JS 点击子元素
                                page.run_js('arguments[0].click();', sub_elem)
                                self._random_delay(0.8, 1.2)
                                if self._verify_chat_opened(contact_name):
                                    logger.info(f"✅ 成功进入聊天: {contact_name} (方法: 点击子元素 {selector})")
                                    click_success = True
                                    break
                        except:
                            continue

                    if click_success:
                        break

            if not click_success:
                logger.error(f"❌ 无法进入聊天: {contact_name}，所有点击方法均失败")
                return False

            return True

        except Exception as e:
            logger.error(f"点击联系人失败: {contact_name}, 错误: {e}")
            return False

    def _verify_chat_opened(self, expected_name: str = None, max_retries: int = 3) -> bool:
        """验证是否成功进入聊天界面

        2026-03-29 验证:
        - 输入框: <textarea> placeholder="请输入消息..."
        - 消息列表: <ul>/<ol> (role=list) 内有 <li>
        - 联系人名: main 区域第一个 div 包含名字
        """
        page = self._get_tab()

        for retry in range(max_retries):
            try:
                # 验证 1: 输入框存在
                input_box = page.ele('tag:textarea', timeout=0.5)
                if not input_box:
                    if retry < max_retries - 1:
                        self._random_delay(0.3, 0.5)
                        continue
                    return False

                # 验证 2: 联系人名 (main 区域包含名字)
                if expected_name:
                    main_area = page.ele('tag:main', timeout=0.5)
                    if main_area:
                        main_text = main_area.text or ''
                        if expected_name in main_text:
                            logger.debug(f"✅ 验证成功: 聊天区包含 '{expected_name}'")
                            return True

                # 验证 3: 消息列表有内容 (在 main 内找)
                main_for_verify = page.ele('tag:main', timeout=0.3)
                msg_list = main_for_verify.ele('tag:ul', timeout=0.3) if main_for_verify else None
                if msg_list:
                    items = msg_list.eles('tag:li', timeout=0.3)
                    if items and len(items) > 0:
                        logger.debug(f"✅ 验证成功: 消息列表有 {len(items)} 条")
                        return True

                # 宽松模式: 输入框存在即可
                if input_box:
                    logger.debug("✅ 验证成功（宽松）: 输入框存在")
                    return True

            except Exception as e:
                logger.debug(f"验证聊天窗口失败: {e}")

            if retry < max_retries - 1:
                self._random_delay(0.3, 0.5)

        return False

    def get_chat_messages(self) -> List[Dict]:
        """获取当前聊天的消息列表 (简化版, 不滚动加载)"""
        my_name = self.config.get('reply', {}).get('my_name', '正在码字的羊')
        page = self._get_tab()
        messages = []

        try:
            main_area = page.ele('tag:main', timeout=3)
            msg_list = main_area.ele('tag:ul', timeout=3) if main_area else None
            if not msg_list:
                logger.warning("未找到消息列表")
                return messages

            items = msg_list.eles('tag:li', timeout=2)
            if not items:
                return messages

            for item in items:
                parsed = self._parse_message_item(item, my_name)
                if parsed:
                    is_self = parsed['role'] == 'assistant'
                    messages.append({
                        'sender': my_name if is_self else 'buyer',
                        'content': parsed['content'],
                        'is_self': is_self
                    })

        except Exception as e:
            logger.error(f"获取聊天消息失败: {e}")

        return messages

    def get_latest_buyer_message(self) -> Optional[str]:
        """获取买家最新的消息"""
        messages = self.get_chat_messages()
        for msg in reversed(messages):
            if not msg.get('is_self', True):
                return msg.get('content')
        return None

    def needs_reply(self) -> bool:
        """检查当前聊天是否需要回复（最后一条是买家消息）"""
        messages = self.get_chat_messages()
        if not messages:
            return False
        
        last_msg = messages[-1]
        needs = not last_msg.get('is_self', True)
        
        if needs:
            logger.info(f"检测到未回复消息: {last_msg.get('content', '')[:30]}...")
        
        return needs

    def get_current_chat_contact_name(self) -> Optional[str]:
        """获取当前打开的聊天窗口的联系人名称

        2026-03-29: 联系人名在 main 区域的第一个 div 中
        """
        page = self._get_tab()
        try:
            main_area = page.ele('tag:main', timeout=2)
            if main_area:
                text = main_area.text or ''
                lines = [l.strip() for l in text.split('\n') if l.strip()]
                if lines:
                    return lines[0]
        except Exception as e:
            logger.debug(f"获取当前聊天联系人失败: {e}")
        return None

    def send_message(self, text: str) -> bool:
        """发送消息（基于 2026-01-14 DOM 测试）"""
        page = self._get_tab()

        delay_min = self.config.get('reply', {}).get('random_delay_min', 1)
        delay_max = self.config.get('reply', {}).get('random_delay_max', 3)
        self._random_delay(delay_min, delay_max)

        try:
            input_box = page.ele('css:textarea', timeout=3)
            if not input_box:
                input_box = page.ele('css:[placeholder*="输入"]', timeout=2)
            if not input_box:
                input_box = page.ele('css:[class*="input"]', timeout=2)

            if not input_box:
                logger.error("未找到输入框")
                return False

            input_box.clear()
            input_box.input(text)
            self._random_delay(0.3, 0.5)

            send_btn = page.ele('text:发 送', timeout=2)
            if not send_btn:
                send_btn = page.ele('text:发送', timeout=2)

            if send_btn:
                send_btn.click()
                logger.info(f"消息已发送: {text[:50]}...")
                return True
            else:
                logger.error("未找到发送按钮")
                return False

        except Exception as e:
            logger.error(f"发送消息失败: {e}")
            return False

    def get_current_contact_name(self) -> Optional[str]:
        """获取当前聊天对象的名称"""
        return self.get_current_chat_contact_name()

    def mark_as_processed(self, msg_id: str):
        """标记消息为已处理"""
        self.processed_ids[msg_id] = time.time()
        self._save_processed_ids()

    def is_processed(self, msg_id: str, time_window: int = 300) -> bool:
        """检查消息是否已处理（默认5分钟窗口）"""
        if msg_id not in self.processed_ids:
            return False
            
        last_processed_time = self.processed_ids[msg_id]
        if time.time() - last_processed_time > time_window:
            # 超过时间窗口，允许重新处理
            return False
            
        return True

    def get_all_chat_messages_dom(self, my_name: str, max_messages: int = 50) -> List[Dict]:
        """
        获取当前聊天窗口的所有消息（含滚动加载）

        2026-03-29 DOM 验证:
        - 消息列表: <ul>/<ol> (role=list)
        - 每条消息: <li> (role=listitem)
        - 买家消息: li > div > img(头像在前) + div(名字+内容)
        - 卖家消息: li > div > div(名字+内容+"已读") + img(头像在后)
        - 日期分隔: 非 li 的 div, 包含日期文本
        - 系统消息: li 带 cursor=pointer, 如 "不想宝贝被砍价?"
        - 懒加载: 需向上滚动加载更早消息

        Args:
            my_name: 我的用户名
            max_messages: 目标消息条数 (默认50)

        Returns:
            消息列表 [{'role': 'user'/'assistant', 'content': '...'}]
        """
        page = self._get_tab()

        try:
            # 1. 定位消息列表容器
            # 必须在 main 内搜索, 避免匹配到导航栏的 ul
            main_area = page.ele('tag:main', timeout=5)
            if not main_area:
                logger.warning("未找到 main 区域")
                return []

            # 消息列表可能加载慢, 轮询等待
            # 如果超时仍未出现, 刷新页面重试
            msg_list = None
            for wait_round in range(10):
                msg_list = main_area.ele('tag:ul', timeout=2)
                if msg_list:
                    break
                time.sleep(2)

            if not msg_list:
                # 刷新重试: 闲鱼有时需要切换对话或刷新才能加载消息
                logger.info("消息列表未加载，尝试刷新页面...")
                page.refresh()
                time.sleep(5)
                main_area = page.ele('tag:main', timeout=5)
                if main_area:
                    for wait_round in range(10):
                        msg_list = main_area.ele('tag:ul', timeout=2)
                        if msg_list:
                            break
                        time.sleep(2)

            if not msg_list:
                logger.warning("未找到消息列表容器 (main 内无 ul)")
                return []

            # 2. 滚动加载: 闲鱼聊天区用 column-reverse 布局
            #    scrollTop=0 是底部(最新消息), 向上滚 = scrollTop 变为负值
            #    滚到最上面 = scrollTop = -(scrollHeight - clientHeight)
            #    容器 class: message-list-reverse--*
            no_new_count = 0
            prev_count = 0

            for scroll_round in range(20):  # 最多滚动20次
                current_items = msg_list.eles('tag:li', timeout=2)
                current_count = len(current_items) if current_items else 0

                if current_count >= max_messages:
                    logger.info(f"已达到目标消息数: {current_count} >= {max_messages}")
                    break

                if current_count == prev_count:
                    no_new_count += 1
                    if no_new_count >= 2:
                        logger.info(f"连续2次无新消息加载，已到顶 (共 {current_count} 条)")
                        break
                else:
                    no_new_count = 0

                prev_count = current_count

                # column-reverse 向上滚动: 找到可滚动容器并设置 scrollTop 到最小值
                try:
                    page.run_js('''
                        const containers = document.querySelectorAll('[class*="message-list-reverse"]');
                        for (const c of containers) {
                            if (c.scrollHeight > c.clientHeight) {
                                c.scrollTop = -(c.scrollHeight - c.clientHeight);
                                break;
                            }
                        }
                    ''')
                except Exception:
                    break

                time.sleep(2)  # 等待懒加载

            # 4. 获取所有 li 元素并解析
            all_items = msg_list.eles('tag:li', timeout=3)
            if not all_items:
                logger.warning("未找到消息项 (li)")
                return []

            messages = []
            for item in all_items:
                parsed = self._parse_message_item(item, my_name)
                if parsed:
                    messages.append(parsed)

            # 统计
            user_count = sum(1 for m in messages if m['type'] == 'user')
            asst_count = sum(1 for m in messages if m['type'] == 'assistant')
            sys_count = sum(1 for m in messages if m['type'] == 'system')
            logger.info(f"共爬取 {len(messages)} 条消息 (用户:{user_count} 卖家:{asst_count} 系统:{sys_count})")
            return messages

        except Exception as e:
            logger.error(f"获取所有聊天消息失败: {e}")
            return []

    def _parse_message_item(self, li_element, my_name: str) -> Optional[Dict]:
        """解析单条消息 (li 元素)

        2026-03-29 验证通过的 DOM 结构:
        li > div > div (keyDiv, 包含2个子元素)
          买家: children[0]=IMG(头像), children[1]=DIV(名字+内容)
          卖家: children[0]=DIV(名字+内容+"已读"), children[1]=IMG(头像)

        infoDiv 结构:
          children[0] = DIV (发送者名字, 纯文本)
          children[1] = DIV (内容包装)
            children[0] = 消息内容
            children[1] = "已读" (仅卖家)
        """
        try:
            full_text = li_element.text or ''
            if not full_text.strip():
                return None

            # 识别系统消息 (保留但标记类型, 不传给 AI)
            system_patterns = ['不想宝贝被砍价', '设置不砍价回复', '卖家已发货',
                               '买家已付款', '交易成功', '交易关闭', '你已发货']
            if any(p in full_text for p in system_patterns):
                return {
                    'role': 'system',
                    'type': 'system',
                    'content': full_text.strip(),
                    'sender': 'system'
                }

            # 定位关键层: li > div > div
            outer_div = li_element.child()  # 第一个子元素 (div)
            if not outer_div:
                return None

            key_div = outer_div.child()  # 第二层 div
            if not key_div:
                return None

            children = key_div.children()
            if not children or len(children) < 2:
                return None

            # 判断发送者: 第一个子元素是 img → 买家
            first_child_tag = children[0].tag.lower() if children[0].tag else ''
            is_buyer = first_child_tag == 'img'

            # 提取 infoDiv
            info_div = children[1] if is_buyer else children[0]

            info_children = info_div.children()
            if not info_children or len(info_children) < 2:
                return None

            # 名字
            sender_name = info_children[0].text.strip() if info_children[0].text else ''

            # 内容: infoDiv.children[1] 是内容包装
            content_wrap = info_children[1]
            content = ''

            wrap_children = content_wrap.children()
            if wrap_children and len(wrap_children) > 0:
                # 取第一个子元素文本 (排除 "已读")
                content = wrap_children[0].text.strip() if wrap_children[0].text else ''
            else:
                content = content_wrap.text.strip() if content_wrap.text else ''

            # 清理
            if not content or content == '已读':
                return None

            return {
                'role': 'user' if is_buyer else 'assistant',
                'type': 'user' if is_buyer else 'assistant',
                'content': content,
                'sender': sender_name
            }

        except Exception as e:
            logger.debug(f"解析消息项失败: {e}")
            return None

