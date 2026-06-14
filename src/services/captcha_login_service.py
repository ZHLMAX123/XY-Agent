#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
验证码登录服务 (重构版 v2)
特点：配置集中、逻辑线性、精简稳健、飞书报错通知
"""

import time
import logging
import random
import requests
from typing import Optional, Dict

logger = logging.getLogger(__name__)

# === 核心选择器配置 (用户指定的真理来源 + CSS 兜底) ===
LOGIN_SELECTORS = {
    # 登录框容器 (用于检测初始状态)
    'container': 'xpath:/html/body/div/div/div[1]/div',
    'sms_container_class': 'login-sms',
    
    # 切换到短信登录按钮
    'switch_sms_btn': 'xpath:/html/body/div/div/div[1]/div/div/a[1]',
    
    # 手机号输入框 (XPath + CSS 兜底)
    'phone_input': 'xpath:/html/body/div/div/div[1]/div/form/div[1]/div[3]/input',
    'phone_input_css': 'css:input[name="fm-sms-login-id"]',
    'phone_input_placeholder': 'css:input[placeholder*="手机号"]',

    # 协议勾选框 (XPath + CSS 兜底)
    'agreement_checkbox': 'xpath:/html/body/div/div/div[1]/div/form/div[9]/div/input',
    'agreement_css': 'css:input[name="fm-agreement-checkbox"]',
    
    # 获取验证码按钮 (XPath + CSS 兜底)
    'get_code_btn': 'xpath:/html/body/div/div/div[1]/div/form/div[2]/div[3]/a',
    'get_code_btn_css': 'css:a.send-btn-link',
    
    # 验证码输入框 (XPath + CSS 兜底)
    'code_input': 'xpath:/html/body/div/div/div[1]/div/form/div[2]/div[2]/input',
    'code_input_css': 'css:input[name="fm-smscode"]',
    'code_input_placeholder': 'css:input[placeholder*="验证码"]',
    
    # 提交登录按钮 (XPath + CSS 兜底)
    'submit_btn': 'xpath:/html/body/div/div/div[1]/div/form/div[7]/button',
    'submit_btn_css': 'css:button.fm-submit.sms-login',
    
    # 保持登录弹窗
    'keep_login_modal': 'text:保持登录状态',
    'keep_login_confirm': 'text:保持',
    'keep_login_dismiss': 'text:不保持',
}


def _find_element(page, selectors_keys: list, timeout: int = 2):
    """按优先级尝试多个选择器找元素"""
    for key in selectors_keys:
        sel = LOGIN_SELECTORS.get(key)
        if not sel:
            continue
        elem = page.ele(sel, timeout=timeout)
        if elem:
            return elem
    return None


class CaptchaLoginService:
    """精简版验证码登录服务 (带飞书通知)"""

    def __init__(self, browser_service, notification_service, config: Dict):
        self.browser = browser_service
        self.notification = notification_service
        
        # n8n 配置
        self.n8n_enabled = config.get('n8n', {}).get('enabled', False)
        self.n8n_get_url = config.get('n8n', {}).get('get_code_url', '')
        self.n8n_poll_interval = config.get('n8n', {}).get('poll_interval', 3)
        self.n8n_poll_timeout = 300 # 5分钟超时

    def _notify_error(self, step: str, reason: str, extra: str = ""):
        """发送飞书错误通知"""
        msg = f"🔐 登录失败\n📍 步骤: {step}\n❌ 原因: {reason}"
        if extra:
            msg += f"\n📝 详情: {extra}"
        try:
            if self.notification:
                self.notification.send_error_notice(
                    error_msg=msg,
                    error_type="登录失败"
                )
        except Exception as e:
            logger.debug(f"飞书通知发送失败: {e}")

    def auto_login_with_captcha(self, username: str, password: str = None, force_sms_login: bool = False) -> bool:
        """执行完整的自动化登录流程"""
        page = self.browser.get_page()
        if not page:
            self._notify_error("初始化", "无法获取浏览器页面对象")
            return False

        # 0. 清理/检查状态
        if force_sms_login:
            try:
                self.browser.clear_login_state(delete_cookie_file=True)
            except: pass
        elif self.browser.check_login_status():
            logger.info("已登录，无需操作")
            self._handle_keep_login(page)
            return True
        else:
            logger.info("Cookie失效或未登录，重新加载页面以触发登录流程...")
            page.get('https://www.goofish.com')

        logger.info(f"开始极简登录流程 (用户: {username})")
        
        if 'goofish.com' not in (page.url or ''):
            page.get('https://www.goofish.com')
        
        # === 1. 等待弹窗 ===
        logger.info("步骤 1/6: 等待登录弹窗...")
        time.sleep(3.0)
        
        # 先处理可能存在的"保持登录"弹窗
        self._handle_keep_login(page)

        # === 2. 确保进入短信模式 ===
        logger.info("步骤 2/6: 检查/切换短信模式...")
        if not self._ensure_sms_mode(page):
            reason = "无法进入短信登录模式，可能登录弹窗未出现或页面结构变更"
            logger.error(f"❌ {reason}")
            self._notify_error("步骤2: 切换短信模式", reason, f"当前URL: {page.url}")
            return False

        # === 3. 填写手机号 & 勾选协议 ===
        logger.info("步骤 3/6: 填写信息 & 勾选协议...")
        if not self._fill_phone_and_agree(page, username):
            reason = "手机号填写或协议勾选失败"
            self._notify_error("步骤3: 填写信息", reason, f"当前URL: {page.url}")
            return False

        # === 4. 获取验证码 ===
        logger.info("步骤 4/6: 请求验证码...")
        baseline_code = self._get_n8n_current_code()
        logger.info(f"n8n基线验证码: {baseline_code} (将忽略此值)")

        if not self._click_get_code(page):
            return False

        # === 5. 等待并填入验证码 ===
        logger.info("步骤 5/6: 等待验证码 (n8n)...")
        code = self._wait_for_code(baseline_code)
        if not code:
            reason = "获取验证码超时 (5分钟内未收到新验证码)"
            logger.error(f"❌ {reason}")
            self._notify_error("步骤5: 等待验证码", reason, 
                             f"n8n地址: {self.n8n_get_url}\n基线码: {baseline_code}")
            return False
        
        if not self._fill_code_input(page, code):
            return False

        # === 6. 提交并验证 ===
        logger.info("步骤 6/6: 提交登录...")
        return self._submit_and_check(page)

    def _get_n8n_current_code(self) -> Optional[str]:
        """获取当前n8n的验证码作为基线"""
        if not self.n8n_enabled: return None
        try:
            resp = requests.get(self.n8n_get_url, timeout=5)
            if resp.status_code == 200:
                data = resp.json()
                if 'stdout' in data: return str(data.get('stdout') or '').strip()
                if 'code' in data: return str(data.get('code') or '').strip()
        except: pass
        return None

    def _ensure_sms_mode(self, page) -> bool:
        """确保在短信模式：优先找输入框，找不到再切"""
        # 1. 直接找手机号输入框 (多种选择器)
        phone_el = _find_element(page, ['phone_input', 'phone_input_css', 'phone_input_placeholder'], timeout=1)
        if phone_el:
            logger.info("✓ 已在短信模式 (发现输入框)")
            return True
        
        # 2. 检查 .login-sms 类
        container = page.ele(LOGIN_SELECTORS['container'], timeout=1)
        if container and LOGIN_SELECTORS['sms_container_class'] in (container.attr('class') or ''):
            logger.info("✓ 已在短信模式 (检查类名)")
            return True

        # 3. 需要切换
        logger.info("点击切换到短信登录...")
        switch_btn = page.ele(LOGIN_SELECTORS['switch_sms_btn'], timeout=2)
        if switch_btn:
            switch_btn.click()
            time.sleep(1.5)
            # 再次确认
            phone_el = _find_element(page, ['phone_input', 'phone_input_css', 'phone_input_placeholder'], timeout=2)
            if phone_el:
                return True
        
        return False

    def _fill_phone_and_agree(self, page, phone) -> bool:
        """填手机号并勾选"""
        # 填手机
        phone_el = _find_element(page, ['phone_input', 'phone_input_css', 'phone_input_placeholder'], timeout=2)
        if not phone_el:
            logger.error("找不到手机输入框")
            return False

        try:
            phone_el.clear()
            phone_el.input(phone)
            time.sleep(0.5)
            logger.info("✓ 手机号已填入")
        except Exception as e:
            logger.error(f"手机号输入失败: {e}")
            # JS 兜底
            try:
                page.run_js(f'''
                    const el = document.querySelector('input[name="fm-sms-login-id"]') || 
                               document.querySelector('input[placeholder*="手机号"]');
                    if (el) {{
                        el.value = '{phone}';
                        el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                        el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                    }}
                ''')
                logger.info("✓ 手机号已填入 (JS 兜底)")
            except Exception as e2:
                logger.error(f"手机号 JS 输入也失败: {e2}")
                return False

        # 勾选协议
        agreement = _find_element(page, ['agreement_checkbox', 'agreement_css'], timeout=2)
        if agreement:
            try:
                if not agreement.states.is_checked:
                    agreement.click() 
                logger.info("✓ 已勾选协议")
            except Exception as e:
                logger.warning(f"协议勾选异常: {e}")
                # JS 兜底
                try:
                    page.run_js('''
                        const cb = document.querySelector('input[name="fm-agreement-checkbox"]');
                        if (cb && !cb.checked) { cb.click(); }
                    ''')
                except: pass
            time.sleep(0.5)
            self._handle_secondary_confirm(page)
            return True
        
        logger.warning("⚠️ 未找到明确的协议框，尝试盲点第一个可见复选框")
        cb = page.ele('css:input[type="checkbox"]', timeout=1)
        if cb:
            cb.click()
            return True
        return False

    def _click_get_code(self, page) -> bool:
        """点击获取验证码"""
        btn = _find_element(page, ['get_code_btn', 'get_code_btn_css'], timeout=2)
        if not btn:
            reason = "找不到'获取验证码'按钮"
            logger.error(reason)
            self._notify_error("步骤4: 获取验证码", reason, f"当前URL: {page.url}")
            return False
        
        try:
            btn.click()
            logger.info("✓ 已点击获取验证码")
        except Exception as e:
            # JS 兜底
            try:
                page.run_js('''
                    const btn = document.querySelector('a.send-btn-link');
                    if (btn) btn.click();
                ''')
                logger.info("✓ 已点击获取验证码 (JS 兜底)")
            except Exception as e2:
                reason = f"获取验证码按钮点击失败: {e2}"
                logger.error(reason)
                self._notify_error("步骤4: 获取验证码", reason)
                return False
        
        # 检查是否频繁
        time.sleep(1)
        freq_text = page.ele('text:上限', timeout=0.5) or page.ele('text:频繁', timeout=0.5)
        if freq_text:
            reason = "触发频控限制 (短信发送频率过高)"
            logger.error(f"❌ {reason}")
            self._notify_error("步骤4: 获取验证码", reason)
            return False
        return True

    def _wait_for_code(self, baseline_code: Optional[str] = None) -> Optional[str]:
        """轮询 n8n 获取验证码 (需不同于 baseline_code)"""
        if not self.n8n_enabled:
            logger.warning("n8n未配置，无法自动获取验证码")
            return None

        start_time = time.time()
        logger.info(f"开启n8n轮询: {self.n8n_get_url}")
        
        while time.time() - start_time < self.n8n_poll_timeout:
            try:
                resp = requests.get(self.n8n_get_url, timeout=10)
                if resp.status_code == 200:
                    data = resp.json()
                    code = None
                    if 'stdout' in data:
                        code = str(data.get('stdout') or '').strip()
                    elif 'code' in data:
                        code = str(data.get('code') or '').strip()
                    
                    if code and code.isdigit() and len(code) >= 4:
                        if code != baseline_code:
                            logger.info(f"收到新验证码: {code}")
                            return code
                        else:
                            if random.random() < 0.1: 
                                logger.debug(f"验证码 {code} 与基线相同，忽略...")
            except Exception as e:
                logger.debug(f"轮询异常: {e}")
            
            time.sleep(self.n8n_poll_interval)
        
        return None

    def _fill_code_input(self, page, code) -> bool:
        """模拟人工填入验证码 (标准输入 + JS 兜底)"""
        code_el = _find_element(page, ['code_input', 'code_input_css', 'code_input_placeholder'], timeout=3)
        if not code_el:
            reason = "找不到验证码输入框"
            logger.error(reason)
            self._notify_error("步骤5: 填入验证码", reason, f"当前URL: {page.url}")
            return False
        
        # 先尝试标准输入
        try:
            code_el.click()
            code_el.clear()
            time.sleep(0.5)
            
            # 逐字输入
            for char in code:
                code_el.input(char)
                time.sleep(random.uniform(0.1, 0.4))
            
            time.sleep(0.5)
            
            # 验证是否填入成功
            filled_val = code_el.attr('value') or ''
            if code in filled_val:
                logger.info(f"✓ 验证码已填入 (标准方式): {code}")
                return True
            else:
                logger.warning(f"标准输入后值不匹配: 期望={code}, 实际={filled_val}")
                raise Exception("值不匹配")
                
        except Exception as e:
            logger.warning(f"标准输入失败 ({e}), 尝试 JS 兜底...")
            
            # JS 兜底: 使用 React 兼容方式设置值
            try:
                page.run_js(f'''
                    const el = document.querySelector('input[name="fm-smscode"]') || 
                               document.querySelector('input[placeholder*="验证码"]');
                    if (el) {{
                        // 聚焦
                        el.focus();
                        el.click();
                        
                        // React 兼容方式
                        const setter = Object.getOwnPropertyDescriptor(
                            window.HTMLInputElement.prototype, 'value'
                        ).set;
                        setter.call(el, '{code}');
                        el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                        el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                    }}
                ''')
                time.sleep(0.5)
                logger.info(f"✓ 验证码已填入 (JS 兜底): {code}")
                return True
            except Exception as e2:
                reason = f"验证码输入完全失败 (标准: {e}, JS: {e2})"
                logger.error(reason)
                self._notify_error("步骤5: 填入验证码", reason)
                return False

    def _submit_and_check(self, page) -> bool:
        """提交并检查"""
        time.sleep(0.5)
        
        logger.info("步骤 6/6: 提交登录...")
        
        # 方法1: 使用配置的选择器找登录按钮
        btn = _find_element(page, ['submit_btn', 'submit_btn_css'], timeout=2)
        
        # 方法2: 通用搜索
        if not btn:
            submit_selectors = [
                'xpath://button[contains(text(), "登录")]',
                'xpath://div[text()="登录"]',
                'xpath://span[text()="登录"]/..',
                'css:button[type="submit"]'
            ]
            
            for sel in submit_selectors:
                candidates = page.eles(sel, timeout=1)
                for c in candidates:
                    if 'header' in (c.xpath or ''): continue
                    if 'nav' in (c.xpath or ''): continue
                    # 排除"保持登录"相关的按钮
                    btn_text = c.text or ''
                    if '保持' in btn_text or '不保持' in btn_text: continue
                    
                    if c.states.is_displayed:
                        btn = c
                        logger.info(f"✓ 找到可用按钮: {sel}")
                        break
                if btn: break
        
        if btn:
            try:
                btn.click()
                logger.info("✓ 已点击登录按钮")
            except Exception as e:
                logger.warning(f"标准点击失败 ({e}), 尝试 JS 点击...")
                try:
                    page.run_js('''
                        const btn = document.querySelector('button.fm-submit.sms-login');
                        if (btn) btn.click();
                    ''')
                    logger.info("✓ 已点击登录按钮 (JS 兜底)")
                except Exception as e2:
                    reason = f"登录按钮点击失败 (标准: {e}, JS: {e2})"
                    logger.error(reason)
                    self._notify_error("步骤6: 提交登录", reason)
                    return False
            
            time.sleep(1)
        else:
            reason = "未找到登录按钮"
            logger.error(f"❌ {reason}")
            self._notify_error("步骤6: 提交登录", reason, f"当前URL: {page.url}")
            return False
            
        # 轮询检查登录状态
        logger.info("开始检查登录结果...")
        for i in range(20):
            time.sleep(1)
            if self.browser.check_login_status():
                logger.info("✅ 登录成功")
                self._handle_keep_login(page)
                try:
                    self.browser.save_cookies()
                    logger.info("Cookie已保存")
                except Exception as e:
                    logger.warning(f"保存Cookie失败: {e}")
                return True
        
        reason = "登录按钮已点击，但20秒内未检测到登录成功状态"
        logger.error(f"❌ {reason}")
        self._notify_error("步骤6: 提交登录", reason, 
                         f"当前URL: {page.url}\n可能原因: 验证码过期/错误, 滑块验证, 账号异常")
        return False

    def _handle_secondary_confirm(self, page):
        """简单的二次确认处理"""
        try:
            btn = page.ele('text:同意并继续', timeout=0.5) or page.ele('text:确定', timeout=0.5)
            if btn and btn.states.is_displayed:
                btn.click()
        except: pass

    def _handle_keep_login(self, page):
        """保持登录"""
        try:
            # 优先找"保持"按钮
            keep_btn = page.ele(LOGIN_SELECTORS['keep_login_confirm'], timeout=1)
            if keep_btn and keep_btn.states.is_displayed:
                # 确认是"保持登录"弹窗中的按钮，不是其他地方的
                btn_class = keep_btn.attr('class') or ''
                if 'keep-login' in btn_class or 'fm-submit' in btn_class:
                    keep_btn.click()
                    logger.info("✓ 已点击'保持'登录")
                    return
            
            # 备用: 检查弹窗
            if page.ele(LOGIN_SELECTORS['keep_login_modal'], timeout=1):
                keep_btn = page.ele(LOGIN_SELECTORS['keep_login_confirm'], timeout=1)
                if keep_btn:
                    keep_btn.click()
                    logger.info("✓ 已点击'保持'登录 (modal)")
        except: pass
