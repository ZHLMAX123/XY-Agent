#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
浏览器控制服务
使用 DrissionPage 控制 Edge/Chrome 浏览器
"""

import json
import logging
import time
import random
from pathlib import Path
from DrissionPage import ChromiumPage, ChromiumOptions
import subprocess
import requests
import threading
import os
import signal

logger = logging.getLogger(__name__)


class BrowserService:
    """浏览器控制服务
    
    支持多实例模式：通过 instance_name 和 port 参数创建多个独立的浏览器实例
    """

    def __init__(self, config: dict, instance_name: str = "default", port: int = 9333):
        """初始化浏览器服务
        
        Args:
            config: 配置字典
            instance_name: 实例名称（用于区分不同浏览器，如 'publish' 或 'message'）
            port: CDP 调试端口（默认 9333，消息实例使用 9334）
        """
        self.config = config
        self.instance_name = instance_name
        self.port = port
        self.page = None
        self.chromium_page = None
        # Cookie 路径根据实例名称区分
        # 所有实例共享同一份 cookie：先登录的浏览器(发布)保存后，消息浏览器启动时直接复用，
        # 避免同一账号二次扫码。(用户数据目录仍按 instance 隔离，互不干扰)
        self.cookie_path = Path(__file__).parent.parent.parent / 'data' / 'cookies.json'
        self.captcha_service = None
        # 全局操作锁：防止多线程并发访问 DrissionPage/CDP
        self._page_operation_lock = threading.RLock()

    def acquire_lock(self):
        """获取页面操作锁（供外部服务调用）"""
        return self._page_operation_lock

    def start_browser(self) -> ChromiumPage:
        """启动浏览器（支持多实例）"""
        browser_config = self.config.get('browser', {})
        browser_type = browser_config.get('type', 'chrome')

        logger.info(f"正在启动 {browser_type} 浏览器 [实例: {self.instance_name}, 端口: {self.port}]...")

        self._cleanup_debug_port(self.port)

        options = ChromiumOptions()
        options.set_local_port(self.port)
        
        # 为不同实例使用独立的用户数据目录
        base_user_data_dir = browser_config.get('user_data_dir', '/tmp/chrome-debug')
        if self.instance_name != "default":
            user_data_dir = f"{base_user_data_dir}_{self.instance_name}"
            options.set_user_data_path(user_data_dir)
            logger.info(f"使用独立用户数据目录: {user_data_dir}")

        if browser_type == 'edge':
            edge_paths = [
                '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
                'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
                'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
            ]
            for path in edge_paths:
                if Path(path).exists():
                    options.set_browser_path(path)
                    break
            else:
                logger.warning("未找到 Edge 路径，尝试自动检测")
        elif browser_type == 'chrome':
            chrome_paths = [
                '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
                '/Applications/Chromium.app/Contents/MacOS/Chromium',
                'C:/Program Files/Google/Chrome/Application/chrome.exe',
                'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
            ]
            for path in chrome_paths:
                if Path(path).exists():
                    options.set_browser_path(path)
                    break
            else:
                logger.warning("未找到 Chrome 路径，使用系统默认")

        if browser_config.get('headless', False):
            options.headless()

        try:
            self.chromium_page = ChromiumPage(options)
        except Exception as e:
            logger.warning(f"连接9333失败，尝试自动启动浏览器: {e}")
            self._launch_browser_process(browser_type)
            self._wait_for_cdp_ready()
            self.chromium_page = ChromiumPage(options)

        self.page = self.chromium_page
        logger.info(f"{browser_type} 浏览器启动成功")
        
        self.load_cookies()
        
        return self.page

    def _wait_for_cdp_ready(self, timeout: int = 15) -> None:
        """等待 CDP 端口就绪"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                resp = requests.get(f'http://127.0.0.1:{self.port}/json/version', timeout=2)
                if resp.status_code == 200:
                    return
            except Exception:
                pass
            time.sleep(0.5)
        raise RuntimeError(f"浏览器 CDP 未就绪，请检查端口 {self.port}")

    def _launch_browser_process(self, browser_type: str):
        """启动浏览器进程（用于自动拉起9333调试）"""
        browser_config = self.config.get('browser', {})
        user_data_dir = browser_config.get('user_data_dir', '/tmp/chrome-debug')

        if browser_type == 'edge':
            candidates = [
                '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
                'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
                'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
            ]
        else:
            candidates = [
                '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
                '/Applications/Chromium.app/Contents/MacOS/Chromium',
                'C:/Program Files/Google/Chrome/Application/chrome.exe',
                'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
            ]

        exe_path = None
        for path in candidates:
            if Path(path).exists():
                exe_path = path
                break

        if not exe_path:
            logger.warning("未找到浏览器可执行文件，无法自动启动")
            return

        # 实际拉起浏览器进程(带远程调试端口 + 独立用户目录)
        import subprocess
        if self.instance_name != "default":
            user_data_dir = f"{user_data_dir}_{self.instance_name}"
        args = [
            exe_path,
            f'--remote-debugging-port={self.port}',
            f'--user-data-dir={user_data_dir}',
            '--no-first-run',
            '--no-default-browser-check',
        ]
        try:
            subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            logger.info(f"已拉起浏览器进程: {exe_path} (port={self.port})")
        except Exception as e:
            logger.error(f"启动浏览器进程失败: {e}")

    def _cleanup_debug_port(self, port: int):
        """清理调试端口占用的浏览器进程"""
        try:
            result = subprocess.run(
                ["lsof", "-i", f":{port}"],
                capture_output=True,
                text=True,
                check=False,
            )
            lines = result.stdout.strip().split("\n")
            if len(lines) <= 1:
                return

            pids = set()
            for line in lines[1:]:
                parts = line.split()
                if len(parts) >= 2 and parts[1].isdigit():
                    pids.add(int(parts[1]))

            if not pids:
                return

            for pid in pids:
                try:
                    os.kill(pid, signal.SIGKILL)
                except Exception:
                    continue

            time.sleep(1)
        except Exception:
            pass

    def navigate_to_message(self):
        """导航到闲鱼消息页面"""
        url = self.config.get('xianyu', {}).get('message_page_url', 'https://www.goofish.com/im')
        logger.info(f"正在导航到消息页面: {url}")
        self.page.get(url)

    def check_login_status(self) -> bool:
        """检查是否已登录（不主动导航，只检查当前页面）"""
        try:
            current_url = self.page.url
            is_goofish_domain = 'goofish.com' in current_url or 'taobao.com' in current_url or 'alipay.com' in current_url
            
            if not is_goofish_domain:
                logger.debug(f"当前URL: {current_url}，跳过DOM检测，仅检查Cookie")
                cookies = self.page.cookies()
                login_cookies = ['unb', 'cookie2', 'sg', '_m_h5_tk']
                found_cookies = [c.get('name') for c in cookies if c.get('name') in login_cookies]
                if len(found_cookies) >= 2:
                    logger.info(f"检测到已登录状态（通过Cookie: {found_cookies}）")
                    return True
                logger.warning(f"非闲鱼域名且无有效Cookie，无法确认登录状态")
                return False

            bottom_login = self.page.ele('text:登录了解精彩内容', timeout=1) or \
                          self.page.ele('text:你好，请登录', timeout=1)
            if bottom_login:
                logger.info("检测到未登录状态（底部登录提示条）")
                return False

            login_prompt = self.page.ele('text:登录后可以更懂你', timeout=1)
            if login_prompt:
                logger.info("检测到未登录状态（登录提示）")
                return False
            
            login_now_btn = self.page.ele('text:立即登录', timeout=0.5)
            if login_now_btn:
                logger.info("检测到未登录状态（立即登录按钮）")
                return False
            
            qrcode_login = self.page.ele('text:扫码登录', timeout=0.5) or \
                          self.page.ele('text:请使用', timeout=0.5) or \
                          self.page.ele('css:.qrcode', timeout=0.5)
            if qrcode_login:
                logger.warning("检测到扫码登录页面（需人工验证）")
                return False

            user_elem = self.page.ele('css:a[href*="/personal"]', timeout=1)
            if user_elem:
                user_text = user_elem.text.strip()
                logger.info(f"检测到已登录状态，用户: {user_text}")
                return True

            cookies = self.page.cookies()
            login_cookies = ['unb', 'cookie2', 'sg', '_m_h5_tk']
            found_cookies = [c.get('name') for c in cookies if c.get('name') in login_cookies]
            if len(found_cookies) >= 2:
                logger.info(f"检测到已登录状态（通过Cookie: {found_cookies}）")
                return True

            my_idle = self.page.ele('text:我的闲鱼', timeout=0.5) or \
                     self.page.ele('text:我卖出的', timeout=0.5) or \
                     self.page.ele('text:我买到的', timeout=0.5)
            if my_idle:
                logger.info("检测到已登录状态（通过个人中心元素）")
                return True

            avatar = self.page.ele('css:img[class*="avatar"]', timeout=1) or \
                    self.page.ele('css:[class*="user-avatar"]', timeout=1)
            if avatar:
                logger.info("检测到已登录状态（通过头像元素）")
                return True

            logger.warning("无法确定登录状态，假设未登录")
            return False

        except Exception as e:
            logger.warning(f"检查登录状态时出错: {e}，假设未登录")
            return False

    def wait_for_manual_login(self, timeout: int = 180, poll_interval: int = 3) -> bool:
        """
        等待用户手动扫码登录。

        打开闲鱼后轮询登录状态，直到检测到已登录或超时。
        浏览器使用持久化用户目录，登录态由 Chrome 自身保存，下次启动可直接复用 Cookie。

        Args:
            timeout: 最长等待秒数
            poll_interval: 轮询间隔秒数

        Returns:
            是否在超时前登录成功
        """
        import time

        try:
            current_url = self.page.url
            if not current_url or 'goofish.com' not in current_url:
                logger.info("打开闲鱼，等待用户扫码登录...")
                self.page.get('https://www.goofish.com')

            logger.info(f"请在浏览器中扫码登录（最多等待 {timeout}s）...")
            deadline = time.time() + timeout
            while time.time() < deadline:
                if self.check_login_status():
                    logger.info("✓ 检测到登录成功！")
                    try:
                        self.save_cookies()  # 持久化登录态，供下次启动 / 另一个浏览器实例复用
                    except Exception as e:
                        logger.warning(f"保存 Cookie 失败（不影响本次登录）: {e}")
                    return True
                time.sleep(poll_interval)

            logger.warning(f"等待登录超时（{timeout}s 内未检测到登录）")
            return False
        except Exception as e:
            logger.error(f"等待手动登录出错: {e}")
            return False

    def ensure_login(self, username: str = None, password: str = None) -> bool:
        """
        确保已登录。

        默认（login.manual=true）：Cookie 登录失败后，等待用户手动扫码登录。
        若 login.manual=false：回退到原自动登录流程（Cookie → 短信验证码 → 密码）。
        
        Args:
            username: 账号（手机号），不传则从 config.json 读取
            password: 密码，不传则从 config.json 读取
            
        Returns:
            是否登录成功
        """
        import time
        import random
        
        try:
            # 1. 导航到闲鱼（如果不在闲鱼页面）
            current_url = self.page.url
            needs_navigate = (
                not current_url or
                current_url == 'about:blank' or
                ('goofish.com' not in current_url and 'taobao.com' not in current_url and 'alipay.com' not in current_url)
            )
            
            if needs_navigate:
                logger.info(f"导航到闲鱼首页（当前URL: {current_url}）")
                self.page.get('https://www.goofish.com')
                time.sleep(random.uniform(1, 2))  # 优化：3-5s->1-2s
            else:
                logger.info(f"已在闲鱼相关页面（{current_url}）")
            
            # 2. 等待页面加载完成后检查登录状态（优化：2s->1s）
            time.sleep(1)
            
            # 3. 检查Cookie登录是否成功
            if self.check_login_status():
                logger.info("✓ Cookie登录成功！")
                return True

            # 默认走「等待用户手动扫码登录」模式（login.manual=true）
            # 设 login.manual=false 可切回下方原自动登录流程
            login_config = self.config.get('login', {})
            if login_config.get('manual', True):
                logger.info("未检测到登录态，进入手动扫码登录模式，请在浏览器中扫码...")
                return self.wait_for_manual_login(
                    timeout=login_config.get('manual_timeout', 180)
                )

            logger.info("Cookie登录失败，尝试短信验证码登录...")
            
            # 4. Cookie登录失败，尝试短信验证码登录
            try:
                from services.captcha_login_service import CaptchaLoginService
                from services.notification_service import NotificationService
                
                # 初始化通知服务（如果还没有）
                notification_service = NotificationService(self.config)
                
                # 初始化验证码登录服务
                captcha_service = CaptchaLoginService(self, notification_service, self.config)
                
                # 尝试短信验证码登录
                if captcha_service.auto_login_with_captcha(username=username):
                    logger.info("✓ 短信验证码登录成功！")
                    return True
                else:
                    logger.warning("短信验证码登录失败，尝试密码登录...")
            except Exception as e:
                logger.warning(f"短信验证码登录出错: {e}，尝试密码登录...")
            
            # 5. 短信验证码登录失败，调用密码登录（最后fallback）
            return self.login(username=username, password=password)
            
        except Exception as e:
            logger.error(f"登录过程出错: {e}")
            return False

    def login(self, username: str = None, password: str = None) -> bool:
        """
        自动登录闲鱼

        Args:
            username: 账号（手机号），不传则从 config.json 读取
            password: 密码，不传则从 config.json 读取

        Returns:
            是否登录成功
        """
        import time
        import random

        try:
            # 1. 从 config.json 读取凭据（如果未传入参数）
            if username is None or password is None:
                login_config = self.config.get('login', {})
                if username is None:
                    username = login_config.get('username')
                if password is None:
                    password = login_config.get('password')

            if not username or not password:
                logger.error("账号或密码为空，请在 config.json 中配置或传入参数")
                return False

            logger.info(f"开始登录流程，账号: {username}")

            # 2. 确保在闲鱼页面（仅在空白页时导航）
            current_url = self.page.url
            needs_navigate = (
                not current_url or
                current_url == 'about:blank' or
                ('goofish.com' not in current_url and 'taobao.com' not in current_url and 'alipay.com' not in current_url)
            )
            
            if needs_navigate:
                logger.info(f"导航到闲鱼首页（当前URL: {current_url}）")
                self.page.get('https://www.goofish.com')
                time.sleep(random.uniform(3, 5))
            else:
                logger.info(f"已在闲鱼相关页面（{current_url}），跳过导航")

            # 3. 检测是否自动弹出登录框（闲鱼首页可能自动弹出）
            logger.info("检测登录弹窗...")
            time.sleep(2)
            
            login_modal_detected = False
            modal_indicators = [
                'text:密码登录',
                'text:短信登录', 
                'text:手机扫码安全登录',
                'css:input[placeholder*="账号"]',
                'css:input[placeholder*="手机"]',
            ]
            
            for selector in modal_indicators:
                try:
                    elem = self.page.ele(selector, timeout=1)
                    if elem and elem.states.is_displayed:
                        logger.info("✓ 检测到自动弹出的登录框")
                        login_modal_detected = True
                        break
                except:
                    continue

            # 4. 如果没有自动弹出，点击右上角登录按钮
            if not login_modal_detected:
                logger.info("未检测到登录框，尝试点击右上角登录按钮...")
                
                login_btn_selectors = [
                    'xpath://a[contains(text(), "登录") and contains(@class, "")]',
                    'xpath://span[contains(text(), "登录")]',
                ]

                login_btn = None
                for selector in login_btn_selectors:
                    try:
                        elements = self.page.eles(selector, timeout=2)
                        for elem in elements:
                            if elem and elem.states.is_displayed:
                                try:
                                    rect = elem.rect
                                    if rect.location and rect.location[1] < 300:
                                        login_btn = elem
                                        logger.info(f"✓ 找到登录按钮: {selector}")
                                        break
                                except:
                                    continue
                        if login_btn:
                            break
                    except:
                        continue

                if login_btn:
                    try:
                        login_btn.click()
                        logger.info("✓ 已点击登录按钮")
                        time.sleep(random.uniform(3, 5))
                    except Exception as e:
                        logger.error(f"❌ 点击登录按钮失败: {e}")
                        return False
                else:
                    logger.error("❌ 未找到登录按钮且无自动弹窗")
                    return False

            # 5. 切换到密码登录tab
            logger.info("切换到密码登录tab...")
            time.sleep(2)
            
            pwd_login_tab = None
            pwd_tab_selectors = [
                'text:密码登录',
                'xpath://div[text()="密码登录"]',
                'xpath://span[text()="密码登录"]',
            ]
            
            for selector in pwd_tab_selectors:
                try:
                    elem = self.page.ele(selector, timeout=2)
                    if elem and elem.states.is_displayed:
                        pwd_login_tab = elem
                        logger.info(f"✓ 找到密码登录tab: {selector}")
                        break
                except:
                    continue

            if pwd_login_tab:
                try:
                    pwd_login_tab.click()
                    logger.info("✓ 已切换到密码登录")
                    time.sleep(random.uniform(2, 3))
                except Exception as e:
                    logger.warning(f"⚠️ 点击密码登录tab失败: {e}")
            else:
                logger.info("⚠️ 未找到密码登录tab，假设已在密码登录页面")
            
            # 6. 填写账号（在登录弹窗内查找，排除页面搜索框）
            logger.info("查找账号输入框...")
            time.sleep(1)
            
            username_input = None
            username_input_selectors = [
                'css:input[type="tel"]',
                'css:input[type="text"]',
                'css:input[placeholder*="手机"]',
                'css:input[placeholder*="账号"]',
            ]

            for selector in username_input_selectors:
                try:
                    inputs = self.page.eles(selector, timeout=2)
                    for inp in inputs:
                        if not inp or not inp.states.is_displayed:
                            continue
                            
                        placeholder = inp.attr('placeholder') or ''
                        parent_html = ''
                        try:
                            parent = inp.parent()
                            if parent:
                                parent_html = parent.html[:200]
                        except:
                            pass
                        
                        is_search_box = (
                            '搜索' in placeholder or 
                            'search' in placeholder.lower() or
                            '搜索' in parent_html or
                            'search' in parent_html.lower() or
                            inp.attr('name') == 'q'
                        )
                        
                        if not is_search_box:
                            username_input = inp
                            logger.info(f"✓ 找到账号输入框: {selector}, placeholder='{placeholder}'")
                            break
                    if username_input:
                        break
                except:
                    continue

            if not username_input:
                logger.error("❌ 未找到账号输入框")
                return False

            username_input.clear()
            time.sleep(random.uniform(0.5, 1))
            for char in username:
                username_input.input(char)
                time.sleep(random.uniform(0.1, 0.3))
            logger.info(f"✓ 账号已填写: {username[:3]}****")
            time.sleep(random.uniform(1, 2))

            # 7. 填写密码（慢速逐字符输入，模拟人工）
            password_input_selectors = [
                'css:input[type="password"]',
                'css:input[placeholder*="密码"]',
                'css:input[name="password"]',
            ]

            password_input = None
            for selector in password_input_selectors:
                try:
                    password_input = self.page.ele(selector, timeout=3)
                    if password_input and password_input.states.is_displayed:
                        logger.info(f"✓ 找到密码输入框: {selector}")
                        break
                except:
                    continue

            if password_input:
                password_input.clear()
                time.sleep(random.uniform(1, 1.5))
                for char in password:
                    password_input.input(char)
                    time.sleep(random.uniform(0.15, 0.45))
                logger.info("✓ 密码已填写")
                time.sleep(random.uniform(1.5, 3))
            else:
                logger.error("❌ 未找到密码输入框，可能需要切换到密码登录tab")
                return False

            # 8. 勾选同意协议（在登录按钮下方，点击登录前必须勾选）
            agreement_selectors = [
                'text:您已阅读并同意',
                'text:闲鱼社区用户服务协议',
                'css:input[type="checkbox"]',
                'css:.checkbox',
                'css:[class*="agreement"]',
                'css:[class*="agree"]',
            ]

            for selector in agreement_selectors:
                try:
                    checkbox = self.page.ele(selector, timeout=1)
                    if checkbox:
                        # 检查是否已勾选
                        is_checked = checkbox.attr('checked') or checkbox.attr('class') and 'checked' in checkbox.attr('class')
                        if not is_checked:
                            checkbox.click()
                            logger.info("已勾选同意协议")
                            time.sleep(random.uniform(1.5, 3))
                        else:
                            logger.info("协议已勾选，跳过")
                        break
                except:
                    continue

            # 9. 点击登录提交按钮
            logger.info("准备点击登录按钮...")
            time.sleep(random.uniform(3, 4.5))

            submit_btn_selectors = [
                'css:button.login-btn',
                'css:button[class*="login"]',
                'css:button[type="submit"]',
                'xpath://button[contains(text(), "登录")]',
                'xpath://button[contains(text(), "登 录")]',
            ]

            submit_btn = None
            for selector in submit_btn_selectors:
                try:
                    btn = self.page.ele(selector, timeout=2)
                    if btn:
                        # 获取按钮文本，检查是否是登录按钮
                        btn_text = btn.text.strip() if btn.text else ''
                        logger.info(f"找到按钮: '{btn_text}' (选择器: {selector})")
                        # 排除掉顶部的登录链接，只要登录框内的提交按钮
                        if '登' in btn_text and len(btn_text) <= 4:
                            submit_btn = btn
                            break
                except Exception as e:
                    logger.debug(f"选择器 {selector} 未匹配: {e}")
                    continue

            if submit_btn:
                logger.info(f"点击登录按钮: '{submit_btn.text}'")
                submit_btn.click()
                logger.info("已点击登录提交按钮，等待响应...")
                time.sleep(random.uniform(9, 15))
            else:
                logger.error("未找到登录提交按钮，尝试按 Enter 键提交")
                if password_input:
                    password_input.input('\n')
                    time.sleep(random.uniform(9, 15))

            # 10. 检查是否出现验证（滑块/扫码/短信）
            captcha_elem = self.page.ele('css:.captcha', timeout=2) or \
                          self.page.ele('css:.slide-verify', timeout=2) or \
                          self.page.ele('text:拖动滑块', timeout=2)
            qrcode_elem = self.page.ele('text:扫码登录', timeout=2) or \
                         self.page.ele('text:请使用淘宝', timeout=2) or \
                         self.page.ele('text:请使用闲鱼', timeout=2)
            sms_elem = self.page.ele('text:短信验证码', timeout=2) or \
                      self.page.ele('text:输入验证码', timeout=2) or \
                      self.page.ele('text:获取验证码', timeout=2) or \
                      self.page.ele('css:input[placeholder*="验证码"]', timeout=2)
            
            if captcha_elem or qrcode_elem or sms_elem:
                if sms_elem:
                    verify_type = "短信验证码"
                elif qrcode_elem:
                    verify_type = "扫码验证"
                else:
                    verify_type = "滑块验证"
                    
                logger.warning("=" * 50)
                logger.warning(f"检测到{verify_type}，请在120秒内手动完成！")
                logger.warning("=" * 50)
                
                for i in range(24):
                    time.sleep(5)
                    if self.check_login_status():
                        logger.info("✓ 人工验证完成，登录成功！")
                        self.save_cookies()
                        return True
                    remaining = 120 - (i + 1) * 5
                    if remaining > 0:
                        logger.info(f"等待人工验证... 剩余 {remaining} 秒")
                
                logger.error("人工验证超时（120秒）")
                return False

            # 11. 等待登录完成，检查是否成功
            time.sleep(random.uniform(6, 9))

            if self.check_login_status():
                logger.info("✓ 登录成功！")
                # 保存Cookie以备后续使用
                self.save_cookies()
                return True
            else:
                logger.warning("登录可能失败，请检查：")
                logger.warning("  1. 账号密码是否正确")
                logger.warning("  2. 是否需要完成滑块验证")
                logger.warning("  3. 是否需要短信验证码")
                logger.warning("  4. 是否已勾选同意协议")
                return False

        except Exception as e:
            logger.error(f"登录过程出错: {e}")
            return False

    def navigate_to_publish(self):
        """导航到闲鱼发布页面"""
        url = "https://www.goofish.com/publish"
        logger.info(f"正在导航到发布页面: {url}")
        self.page.get(url)

    def save_cookies(self):
        """保存Cookie到文件"""
        if self.page:
            cookies = self.page.cookies()
            self.cookie_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.cookie_path, 'w', encoding='utf-8') as f:
                json.dump(cookies, f, ensure_ascii=False, indent=2)
            logger.info(f"Cookie已保存到: {self.cookie_path}")

    def load_cookies(self, refresh_after_load: bool = False) -> bool:
        """从文件加载Cookie"""
        try:
            if not self.cookie_path.exists():
                logger.info("无已保存的Cookie")
                return False
            
            with open(self.cookie_path, 'r', encoding='utf-8') as f:
                cookies = json.load(f)
            
            if not cookies:
                logger.info("Cookie文件为空")
                return False
            
            if self.page:
                current_url = self.page.url
                if not current_url or current_url == 'about:blank':
                    self.page.get("https://www.goofish.com/")
                    time.sleep(1)
                
                for cookie in cookies:
                    try:
                        name = cookie.get('name')
                        value = cookie.get('value')
                        domain = cookie.get('domain', '.goofish.com')
                        if name and value:
                            self.page.set.cookies({
                                'name': name,
                                'value': value,
                                'domain': domain,
                                'path': cookie.get('path', '/')
                            })
                    except Exception as e:
                        logger.debug(f"设置Cookie失败: {cookie.get('name')}, {e}")
                        continue
                
                logger.info(f"已加载 {len(cookies)} 个Cookie")
                
                if refresh_after_load:
                    self.page.refresh()
                    time.sleep(2)
                
                return True
        except Exception as e:
            logger.warning(f"加载Cookie失败: {e}")
        return False

    def clear_login_state(self, delete_cookie_file: bool = False) -> None:
        """清理浏览器登录态（cookies + storage）"""
        try:
            if self.page:
                try:
                    self.page.set.cookies.clear()
                except Exception:
                    pass
                try:
                    self.page.clear_cache(local_storage=True, session_storage=True)
                except Exception:
                    pass
            if delete_cookie_file and self.cookie_path.exists():
                try:
                    self.cookie_path.unlink()
                except Exception:
                    pass
        except Exception:
            pass

    def close_browser(self):
        """关闭浏览器"""
        try:
            if self.chromium_page:
                self.chromium_page.quit()
                logger.info("浏览器已关闭")
        except Exception as e:
            logger.warning(f"关闭浏览器时出错: {e}")

    def get_page(self) -> ChromiumPage:
        """获取页面对象"""
        return self.page

    def get_all_tabs(self) -> list:
        """获取所有标签页"""
        if self.page:
            return self.page.get_tabs()
        return []

    def get_current_tab_id(self) -> str:
        """获取当前标签页ID"""
        if self.page:
            return self.page.tab_id
        return ""

    def new_tab(self, url: str = None) -> str:
        """新开标签页并返回标签页ID"""
        if not self.chromium_page:
            return ""
        
        new_tab = self.chromium_page.new_tab(url)
        tab_id = new_tab.tab_id if hasattr(new_tab, 'tab_id') else str(new_tab)
        logger.info(f"已新开标签页: {tab_id}, URL: {url or '空白页'}")
        return tab_id

    def get_tab_object(self, tab_id: str):
        """
        获取指定标签页对象（不切换当前激活的标签页）
        
        Args:
            tab_id: 标签页ID
            
        Returns:
            ChromiumTab 对象 或 None
        """
        if not self.chromium_page:
            return None
            
        try:
            return self.chromium_page.get_tab(tab_id)
        except Exception as e:
            logger.warning(f"获取标签页对象失败: {e}")
            return None

    def switch_to_tab(self, tab_id: str) -> bool:
        """切换到指定标签页"""
        if not self.chromium_page:
            return False
        
        try:
            tab = self.chromium_page.get_tab(tab_id)
            if tab:
                self.page = tab
                logger.info(f"已切换到标签页: {tab_id}")
                return True
            else:
                logger.warning(f"未找到标签页: {tab_id}")
                return False
        except Exception as e:
            logger.warning(f"切换标签页失败: {e}")
            return False

    def close_tab(self, tab_id: str = None) -> bool:
        """关闭指定标签页（默认关闭当前标签页）"""
        if not self.page:
            return False
        
        try:
            if tab_id:
                tab = self.page.get_tab(tab_id)
                tab.close()
            else:
                self.page.close()
            logger.info(f"已关闭标签页: {tab_id or '当前'}")
            return True
        except Exception as e:
            logger.warning(f"关闭标签页失败: {e}")
            return False

    def close_other_tabs(self, keep_tab_id: str = None) -> int:
        """关闭其他所有标签页，保留指定标签页"""
        if not self.page:
            return 0
        
        closed_count = 0
        current_tab = keep_tab_id or self.get_current_tab_id()
        
        try:
            all_tabs = self.get_all_tabs()
            for tab in all_tabs:
                tab_id = tab.tab_id if hasattr(tab, 'tab_id') else str(tab)
                if tab_id != current_tab:
                    try:
                        tab.close()
                        closed_count += 1
                    except Exception:
                        pass
            
            if current_tab:
                self.switch_to_tab(current_tab)
            
            logger.info(f"已关闭 {closed_count} 个其他标签页")
        except Exception as e:
            logger.warning(f"关闭其他标签页时出错: {e}")
        
        return closed_count
