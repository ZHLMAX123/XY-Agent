#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""闲鱼RPA GUI界面 - 增强版"""

import json
import logging
import threading
import time
import customtkinter as ctk
from datetime import datetime
from pathlib import Path
from typing import Optional

from services import BrowserService, MessageService, ReplyService, NotificationService, ProductService
from services.message_handler import MessageReplyHandler
from scheduler.task_scheduler import TaskScheduler

logger = logging.getLogger(__name__)

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class XianyuRPAApp:
    """闲鱼RPA GUI应用 - 增强版"""

    def __init__(self, config: dict, config_path: Optional[Path] = None):
        self.config = config
        self.config_path = config_path
        self.root = ctk.CTk()
        self.root.title("闲鱼RPA - 自动客服系统 v2.0")
        self.root.geometry("1000x750")
        self.root.minsize(900, 650)
        
        # ✅ 修复布局自适应：配置根窗口的 grid 权重
        self.root.grid_rowconfigure(0, weight=1)
        self.root.grid_columnconfigure(0, weight=1)

        # 双浏览器架构：发布与消息分离
        self.browser_service = None  # 兼容旧代码，指向 publish_browser
        self.publish_browser = None  # 发布专用浏览器 (9333)
        self.message_browser = None  # 消息专用浏览器 (9334)
        
        self.message_service = None
        self.reply_service = None
        self.notification_service = None
        self.product_service = None
        self.scheduler = None
        self.message_reply_handler = None
        self.tab_manager = None

        self.is_running = False
        self.is_logged_in = False
        
        self.stats = {
            'messages_received': 0,
            'messages_replied': 0,
            'products_published': 0,
            'errors': 0,
            'start_time': None
        }

        self._build_ui()
        self._setup_status_update()

    def _setup_status_update(self):
        """设置定时更新状态"""
        def update_status():
            if self.is_running and self.stats['start_time']:
                elapsed = time.time() - self.stats['start_time']
                hours, remainder = divmod(int(elapsed), 3600)
                minutes, seconds = divmod(remainder, 60)
                runtime = f"{hours:02d}:{minutes:02d}:{seconds:02d}"
                self.runtime_label.configure(text=f"运行时间: {runtime}")
            self.root.after(1000, update_status)
        self.root.after(1000, update_status)

    def _build_ui(self):
        """构建用户界面"""
        # ✅ 修复布局自适应：使用 grid 代替 pack 以获得更好的控制
        self.main_frame = ctk.CTkFrame(self.root)
        self.main_frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        
        # 配置 main_frame 的 grid 权重
        self.main_frame.grid_rowconfigure(2, weight=3)  # 标签页占更多空间
        self.main_frame.grid_rowconfigure(3, weight=1)  # 日志面板
        self.main_frame.grid_columnconfigure(0, weight=1)

        self._build_header_panel()
        self._build_control_panel()

        self.tabview = ctk.CTkTabview(self.main_frame)
        self.tabview.grid(row=2, column=0, sticky="nsew", padx=5, pady=5)

        self.tab_autoreply = self.tabview.add("🤖 自动客服")
        self.tab_product = self.tabview.add("📦 商品上架")
        self.tab_settings = self.tabview.add("⚙️ 设置")

        self._build_config_panel(self.tab_autoreply)
        self._build_product_panel(self.tab_product)
        self._build_settings_panel(self.tab_settings)

        self._build_log_panel()

    def _build_header_panel(self):
        """构建头部状态面板"""
        header_frame = ctk.CTkFrame(self.main_frame, fg_color="#1a1a2e")
        header_frame.grid(row=0, column=0, sticky="ew", padx=5, pady=(5, 2))

        title_label = ctk.CTkLabel(
            header_frame,
            text="🐟 闲鱼RPA 自动化系统",
            font=("Arial", 18, "bold"),
            text_color="#4dabf7"
        )
        title_label.pack(side="left", padx=15, pady=10)

        stats_frame = ctk.CTkFrame(header_frame, fg_color="transparent")
        stats_frame.pack(side="right", padx=15, pady=5)

        self.msg_received_label = ctk.CTkLabel(
            stats_frame, text="📨 收到: 0", font=("Arial", 11)
        )
        self.msg_received_label.pack(side="left", padx=10)

        self.msg_replied_label = ctk.CTkLabel(
            stats_frame, text="💬 回复: 0", font=("Arial", 11)
        )
        self.msg_replied_label.pack(side="left", padx=10)

        self.products_label = ctk.CTkLabel(
            stats_frame, text="📦 发布: 0", font=("Arial", 11)
        )
        self.products_label.pack(side="left", padx=10)

        self.runtime_label = ctk.CTkLabel(
            stats_frame, text="⏱️ 运行时间: --:--:--", font=("Arial", 11)
        )
        self.runtime_label.pack(side="left", padx=10)

    def _build_control_panel(self):
        """构建控制面板"""
        control_frame = ctk.CTkFrame(self.main_frame)
        control_frame.grid(row=1, column=0, sticky="ew", padx=5, pady=5)

        left_frame = ctk.CTkFrame(control_frame, fg_color="transparent")
        left_frame.pack(side="left", fill="x", expand=True)

        self.status_indicator = ctk.CTkLabel(
            left_frame,
            text="●",
            font=("Arial", 20),
            text_color="#6c757d"
        )
        self.status_indicator.pack(side="left", padx=(10, 5))

        self.status_label = ctk.CTkLabel(
            left_frame,
            text="未启动",
            font=("Arial", 14, "bold")
        )
        self.status_label.pack(side="left", padx=5)

        self.enable_publish_var = ctk.BooleanVar(value=True)
        self.enable_reply_var = ctk.BooleanVar(value=True)

        self.publish_chk = ctk.CTkCheckBox(
            left_frame, 
            text="商品批量上架", 
            variable=self.enable_publish_var,
            width=80
        )
        self.publish_chk.pack(side="left", padx=15)

        self.reply_chk = ctk.CTkCheckBox(
            left_frame, 
            text="自动回复", 
            variable=self.enable_reply_var,
            width=80
        )
        self.reply_chk.pack(side="left", padx=5)

        # 手机号输入框
        ctk.CTkLabel(left_frame, text="手机号:", width=50).pack(side="left", padx=5)
        self.phone_entry = ctk.CTkEntry(left_frame, width=120)
        self.phone_entry.pack(side="left", padx=5)
        
        current_phone = self.config.get('login', {}).get('username', '')
        self.phone_entry.insert(0, current_phone)
        
        self.phone_entry.bind("<FocusOut>", self._on_phone_change)
        self.phone_entry.bind("<Return>", self._on_phone_change)
        
        # ===== 快速配置区域 =====
        quick_config_frame = ctk.CTkFrame(control_frame, fg_color="transparent")
        quick_config_frame.pack(side="left", padx=20, fill="x", expand=True)
        
        # Webhook快速配置
        ctk.CTkLabel(quick_config_frame, text="飞书Webhook:", width=90, anchor="e").grid(row=0, column=0, padx=(0, 5), sticky="e")
        self.webhook_quick_entry = ctk.CTkEntry(quick_config_frame, width=280, placeholder_text="快速修改Webhook URL")
        self.webhook_quick_entry.grid(row=0, column=1, padx=5)
        self.webhook_quick_entry.insert(0, self.config.get('feishu', {}).get('webhook_url', ''))
        self.webhook_quick_entry.bind("<FocusOut>", self._on_webhook_change)
        self.webhook_quick_entry.bind("<Return>", self._on_webhook_change)
        
        # 快速回复话术配置
        ctk.CTkLabel(quick_config_frame, text="快速回复:", width=90, anchor="e").grid(row=1, column=0, padx=(0, 5), pady=(5, 0), sticky="e")
        self.quick_reply_entry = ctk.CTkEntry(quick_config_frame, width=280, placeholder_text="自定义快速回复话术")
        self.quick_reply_entry.grid(row=1, column=1, padx=5, pady=(5, 0))
        default_quick_reply = self.config.get('reply', {}).get('quick_reply', '亲亲您好，在的，都可以做的哦～')
        self.quick_reply_entry.insert(0, default_quick_reply)
        self.quick_reply_entry.bind("<FocusOut>", self._on_quick_reply_change)
        self.quick_reply_entry.bind("<Return>", self._on_quick_reply_change)
        
        # 配置快速grid比例
        quick_config_frame.grid_columnconfigure(1, weight=1)

        self.login_label = ctk.CTkLabel(
            left_frame,
            text="| 登录: 未登录",
            font=("Arial", 12),
            text_color="#868e96"
        )
        self.login_label.pack(side="left", padx=10)

        right_frame = ctk.CTkFrame(control_frame, fg_color="transparent")
        right_frame.pack(side="right")

        self.start_btn = ctk.CTkButton(
            right_frame,
            text="▶ 启动",
            command=self._on_start,
            width=100,
            fg_color="#2ecc71",
            hover_color="#27ae60"
        )
        self.start_btn.pack(side="right", padx=5)

        self.stop_btn = ctk.CTkButton(
            right_frame,
            text="■ 停止",
            command=self._on_stop,
            width=100,
            state="disabled",
            fg_color="#e74c3c",
            hover_color="#c0392b"
        )
        self.stop_btn.pack(side="right", padx=5)

        # 已移除"打开浏览器"按钮 - 点击"启动"会自动打开浏览器


    def _build_settings_panel(self, parent):
        """构建设置面板"""
        settings_frame = ctk.CTkScrollableFrame(parent)
        settings_frame.pack(fill="both", expand=True, padx=5, pady=5)

        provider_frame = ctk.CTkFrame(settings_frame)
        provider_frame.pack(fill="x", padx=5, pady=10)

        ctk.CTkLabel(
            provider_frame, 
            text="🤖 AI 服务提供商", 
            font=("Arial", 14, "bold")
        ).pack(anchor="w", padx=10, pady=5)

        provider_select_frame = ctk.CTkFrame(provider_frame, fg_color="transparent")
        provider_select_frame.pack(fill="x", padx=10, pady=5)

        ctk.CTkLabel(provider_select_frame, text="当前提供商:", width=100).pack(side="left")
        
        self.provider_var = ctk.StringVar(value=self.config.get('ai_service', {}).get('provider', 'doubao'))
        self.provider_combo = ctk.CTkComboBox(
            provider_select_frame,
            values=["doubao", "deepseek"],
            variable=self.provider_var,
            command=self._on_provider_change,
            width=150
        )
        self.provider_combo.pack(side="left", padx=10)

        provider_info = ctk.CTkLabel(
            provider_select_frame,
            text="豆包: 快速响应 | DeepSeek: 深度推理",
            text_color="#868e96",
            font=("Arial", 11)
        )
        provider_info.pack(side="left", padx=20)

        doubao_frame = ctk.CTkFrame(settings_frame)
        doubao_frame.pack(fill="x", padx=5, pady=10)

        ctk.CTkLabel(
            doubao_frame, 
            text="🔷 豆包配置", 
            font=("Arial", 13, "bold")
        ).pack(anchor="w", padx=10, pady=5)

        doubao_key_frame = ctk.CTkFrame(doubao_frame, fg_color="transparent")
        doubao_key_frame.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(doubao_key_frame, text="API Key:", width=80).pack(side="left")
        self.doubao_key_entry = ctk.CTkEntry(doubao_key_frame, show="*", width=400)
        self.doubao_key_entry.pack(side="left", padx=5)
        doubao_config = self.config.get('ai_service', {}).get('providers', {}).get('doubao', {})
        self.doubao_key_entry.insert(0, doubao_config.get('api_key', ''))

        doubao_model_frame = ctk.CTkFrame(doubao_frame, fg_color="transparent")
        doubao_model_frame.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(doubao_model_frame, text="Model:", width=80).pack(side="left")
        self.doubao_model_entry = ctk.CTkEntry(doubao_model_frame, width=300)
        self.doubao_model_entry.pack(side="left", padx=5)
        self.doubao_model_entry.insert(0, doubao_config.get('model', 'doubao-seed-1-8-251228'))

        deepseek_frame = ctk.CTkFrame(settings_frame)
        deepseek_frame.pack(fill="x", padx=5, pady=10)

        ctk.CTkLabel(
            deepseek_frame, 
            text="🔶 DeepSeek配置", 
            font=("Arial", 13, "bold")
        ).pack(anchor="w", padx=10, pady=5)

        deepseek_key_frame = ctk.CTkFrame(deepseek_frame, fg_color="transparent")
        deepseek_key_frame.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(deepseek_key_frame, text="API Key:", width=80).pack(side="left")
        self.deepseek_key_entry = ctk.CTkEntry(deepseek_key_frame, show="*", width=400)
        self.deepseek_key_entry.pack(side="left", padx=5)
        deepseek_config = self.config.get('ai_service', {}).get('providers', {}).get('deepseek', {})
        self.deepseek_key_entry.insert(0, deepseek_config.get('api_key', ''))

        deepseek_model_frame = ctk.CTkFrame(deepseek_frame, fg_color="transparent")
        deepseek_model_frame.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(deepseek_model_frame, text="Model:", width=80).pack(side="left")
        self.deepseek_model_combo = ctk.CTkComboBox(
            deepseek_model_frame,
            values=["deepseek-chat", "deepseek-reasoner"],
            width=200
        )
        self.deepseek_model_combo.pack(side="left", padx=5)
        self.deepseek_model_combo.set(deepseek_config.get('model', 'deepseek-chat'))

        feishu_frame = ctk.CTkFrame(settings_frame)
        feishu_frame.pack(fill="x", padx=5, pady=10)

        ctk.CTkLabel(
            feishu_frame, 
            text="📢 飞书通知配置", 
            font=("Arial", 13, "bold")
        ).pack(anchor="w", padx=10, pady=5)

        webhook_frame = ctk.CTkFrame(feishu_frame, fg_color="transparent")
        webhook_frame.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(webhook_frame, text="Webhook:", width=80).pack(side="left")
        self.webhook_entry = ctk.CTkEntry(webhook_frame, width=450)
        self.webhook_entry.pack(side="left", padx=5)
        self.webhook_entry.insert(0, self.config.get('feishu', {}).get('webhook_url', ''))

        test_btn = ctk.CTkButton(
            webhook_frame,
            text="测试",
            command=self._on_test_webhook,
            width=60
        )
        test_btn.pack(side="left", padx=5)

        btn_frame = ctk.CTkFrame(settings_frame, fg_color="transparent")
        btn_frame.pack(fill="x", padx=5, pady=15)

        ctk.CTkButton(
            btn_frame,
            text="💾 保存所有配置",
            command=self._on_save_config,
            width=150,
            fg_color="#3498db",
            hover_color="#2980b9"
        ).pack(side="left", padx=10)

        ctk.CTkButton(
            btn_frame,
            text="🔄 重置配置",
            command=self._on_reset_config,
            width=120,
            fg_color="#95a5a6",
            hover_color="#7f8c8d"
        ).pack(side="left", padx=5)

    def _on_phone_change(self, event=None):
        """手机号修改回调"""
        new_phone = self.phone_entry.get().strip()
        if new_phone:
            # 更新内存配置
            if 'login' not in self.config:
                self.config['login'] = {}
            
            old_phone = self.config['login'].get('username', '')
            if new_phone != old_phone:
                self.config['login']['username'] = new_phone
                self._log(f"手机号已更新为: {new_phone}", level="info")
                
                # 自动保存到文件
                if self.config_path:
                    try:
                        with open(self.config_path, 'w', encoding='utf-8') as f:
                            json.dump(self.config, f, ensure_ascii=False, indent=2)
                    except Exception as e:
                        logger.error(f"更新手机号失败: {e}")

    def _on_webhook_change(self, event=None):
        """Webhook修改回调"""
        try:
            new_webhook = self.webhook_quick_entry.get().strip()
            if new_webhook:
                if 'feishu' not in self.config:
                    self.config['feishu'] = {}
                self.config['feishu']['webhook_url'] = new_webhook
                self._log(f"✓ Webhook已更新", level="info")
                self._save_config_to_file()
                
                # 重新初始化通知服务
                if hasattr(self, 'notification_service') and self.notification_service:
                    from services.notification_service import NotificationService
                    self.notification_service = NotificationService(self.config)
                    logger.info("通知服务已重新初始化")
        except Exception as e:
            logger.error(f"更新Webhook失败: {e}")

    def _on_quick_reply_change(self, event=None):
        """快速回复话术修改回调"""
        try:
            new_reply = self.quick_reply_entry.get().strip()
            if new_reply:
                if 'reply' not in self.config:
                    self.config['reply'] = {}
                self.config['reply']['quick_reply'] = new_reply
                self._log(f"✓ 快速回复话术已更新: {new_reply[:30]}...", level="info")
                self._save_config_to_file()
                
                # 更新reply_service配置（如果已初始化）
                if hasattr(self, 'reply_service') and self.reply_service:
                    self.reply_service.config = self.config
                    logger.info("回复服务配置已更新")
        except Exception as e:
            logger.error(f"更新快速回复话术失败: {e}")

    def _save_config_to_file(self):
        """保存配置到文件"""
        if self.config_path:
            try:
                import json
                with open(self.config_path, 'w', encoding='utf-8') as f:
                    json.dump(self.config, f, ensure_ascii=False, indent=2)
                logger.info("配置已保存到文件")
            except Exception as e:
                logger.error(f"保存配置文件失败: {e}")

    def _on_provider_change(self, choice):
        """切换AI提供商"""
        self.config['ai_service']['provider'] = choice
        self._log(f"🤖 AI提供商已切换为: {choice}", level="info")

    def _on_test_webhook(self):
        """测试飞书Webhook"""
        webhook_url = self.webhook_entry.get().strip()
        if not webhook_url or webhook_url == 'YOUR_FEISHU_WEBHOOK':
            self._log("⚠️ 请先配置Webhook URL", level="warning")
            return

        self._log("📢 正在测试飞书通知...")
        
        def test():
            try:
                test_config = {'feishu': {'webhook_url': webhook_url}}
                service = NotificationService(test_config)
                if service.test_connection():
                    self._log("✅ 飞书通知测试成功！请检查飞书群消息", level="success")
                else:
                    self._log("❌ 飞书通知测试失败，请检查Webhook配置", level="error")
            except Exception as e:
                self._log(f"❌ 测试失败: {e}", level="error")

        threading.Thread(target=test, daemon=True).start()

    def _on_reset_config(self):
        """重置配置"""
        self._log("🔄 配置已重置为默认值", level="info")

    def _build_config_panel(self, parent=None):
        """构建自动客服配置面板"""
        if parent is None:
            parent = self.main_frame
        config_frame = ctk.CTkScrollableFrame(parent)
        config_frame.pack(fill="both", expand=True, padx=5, pady=5)

        reply_frame = ctk.CTkFrame(config_frame)
        reply_frame.pack(fill="x", padx=5, pady=10)

        ctk.CTkLabel(
            reply_frame, 
            text="💬 自动回复设置", 
            font=("Arial", 13, "bold")
        ).pack(anchor="w", padx=10, pady=5)

        auto_reply_frame = ctk.CTkFrame(reply_frame, fg_color="transparent")
        auto_reply_frame.pack(fill="x", padx=10, pady=5)

        self.auto_reply_var = ctk.BooleanVar(value=self.config.get('reply', {}).get('auto_reply_enabled', True))
        self.auto_reply_switch = ctk.CTkSwitch(
            auto_reply_frame,
            text="启用自动回复",
            variable=self.auto_reply_var,
            onvalue=True,
            offvalue=False
        )
        self.auto_reply_switch.pack(side="left", padx=5)

        # 我的昵称配置
        my_name_frame = ctk.CTkFrame(reply_frame, fg_color="transparent")
        my_name_frame.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(my_name_frame, text="我的昵称:", width=80).pack(side="left")
        self.my_name_entry = ctk.CTkEntry(my_name_frame, width=200, placeholder_text="正在码字的羊")
        self.my_name_entry.pack(side="left", padx=5)
        self.my_name_entry.insert(0, self.config.get('reply', {}).get('my_name', '正在码字的羊'))
        ctk.CTkLabel(my_name_frame, text="(用于识别自己发送的消息)", text_color="#868e96").pack(side="left", padx=10)

        delay_frame = ctk.CTkFrame(reply_frame, fg_color="transparent")
        delay_frame.pack(fill="x", padx=10, pady=5)

        ctk.CTkLabel(delay_frame, text="回复延迟:", width=80).pack(side="left")
        self.delay_min_entry = ctk.CTkEntry(delay_frame, width=60, placeholder_text="2")
        self.delay_min_entry.pack(side="left", padx=2)
        self.delay_min_entry.insert(0, str(self.config.get('reply', {}).get('random_delay_min', 2)))
        ctk.CTkLabel(delay_frame, text="~").pack(side="left", padx=2)
        self.delay_max_entry = ctk.CTkEntry(delay_frame, width=60, placeholder_text="6")
        self.delay_max_entry.pack(side="left", padx=2)
        self.delay_max_entry.insert(0, str(self.config.get('reply', {}).get('random_delay_max', 6)))
        ctk.CTkLabel(delay_frame, text="秒 (模拟真人延迟)", text_color="#868e96").pack(side="left", padx=10)

        transfer_frame = ctk.CTkFrame(config_frame)
        transfer_frame.pack(fill="x", padx=5, pady=10)

        ctk.CTkLabel(
            transfer_frame, 
            text="🙋 转人工关键词", 
            font=("Arial", 13, "bold")
        ).pack(anchor="w", padx=10, pady=5)

        keyword_frame = ctk.CTkFrame(transfer_frame, fg_color="transparent")
        keyword_frame.pack(fill="x", padx=10, pady=5)

        keywords = self.config.get('reply', {}).get('transfer_keywords', ['投诉', '退款', '人工', '客服'])
        self.keywords_entry = ctk.CTkEntry(keyword_frame, width=500)
        self.keywords_entry.pack(side="left", padx=5)
        self.keywords_entry.insert(0, ', '.join(keywords))
        ctk.CTkLabel(
            keyword_frame, 
            text="逗号分隔", 
            text_color="#868e96"
        ).pack(side="left", padx=10)

        prompt_frame = ctk.CTkFrame(config_frame)
        prompt_frame.pack(fill="both", expand=True, padx=5, pady=10)

        ctk.CTkLabel(
            prompt_frame, 
            text="📝 系统提示词 (System Prompt)", 
            font=("Arial", 13, "bold")
        ).pack(anchor="w", padx=10, pady=5)

        self.prompt_text = ctk.CTkTextbox(prompt_frame, height=150)
        self.prompt_text.pack(fill="both", expand=True, padx=10, pady=5)
        self.prompt_text.insert("1.0", self.config.get('reply', {}).get('system_prompt', ''))

    def _build_product_panel(self, parent):
        """构建商品上架面板"""
        product_frame = ctk.CTkScrollableFrame(parent)
        product_frame.pack(fill="both", expand=True, padx=5, pady=5)

        search_frame = ctk.CTkFrame(product_frame)
        search_frame.pack(fill="x", padx=5, pady=5)

        ctk.CTkLabel(search_frame, text="搜索设置", font=("Arial", 12, "bold")).pack(anchor="w", padx=5, pady=2)

        ctk.CTkLabel(search_frame, text="关键词:", width=60).pack(side="left")
        self.search_keywords_entry = ctk.CTkEntry(
            search_frame, 
            width=300, 
            placeholder_text="关键词1;关键词2/关键词3 (用;或/分割)"
        )
        self.search_keywords_entry.pack(side="left", padx=5, fill="x", expand=True)
        
        # 默认搜索关键词留空，由用户自行输入（多个用 ; 或 / 分隔）

        ctk.CTkLabel(search_frame, text="数量:", width=40).pack(side="left", padx=5)
        self.publish_count_entry = ctk.CTkEntry(search_frame, width=60, placeholder_text="20")
        self.publish_count_entry.pack(side="left", padx=5)
        self.publish_count_entry.insert(0, "20")

        # 竞品URL输入
        url_frame = ctk.CTkFrame(product_frame)
        url_frame.pack(fill="x", padx=5, pady=5)

        ctk.CTkLabel(url_frame, text="竞品商品链接:", width=100).pack(side="left", padx=5)
        self.product_url_entry = ctk.CTkEntry(url_frame, width=500, placeholder_text="输入闲鱼商品URL，如 https://www.goofish.com/item?id=xxx")
        self.product_url_entry.pack(side="left", padx=5, fill="x", expand=True)

        # 操作按钮
        btn_frame = ctk.CTkFrame(product_frame)
        btn_frame.pack(fill="x", padx=5, pady=5)

        self.extract_btn = ctk.CTkButton(
            btn_frame,
            text="提取竞品信息",
            command=self._on_extract_product,
            width=120
        )
        self.extract_btn.pack(side="left", padx=5)

        self.publish_btn = ctk.CTkButton(
            btn_frame,
            text="一键复制上架",
            command=self._on_copy_publish,
            width=120
        )
        self.publish_btn.pack(side="left", padx=5)



        # 商品信息预览
        preview_frame = ctk.CTkFrame(product_frame)
        preview_frame.pack(fill="both", expand=True, padx=5, pady=5)

        ctk.CTkLabel(preview_frame, text="商品信息预览", font=("Arial", 12, "bold")).pack(anchor="w", padx=5)

        # 标题
        title_frame = ctk.CTkFrame(preview_frame)
        title_frame.pack(fill="x", padx=5, pady=2)
        ctk.CTkLabel(title_frame, text="标题:", width=60).pack(side="left")
        self.product_title_entry = ctk.CTkEntry(title_frame, width=500)
        self.product_title_entry.pack(side="left", padx=5, fill="x", expand=True)

        # 描述
        desc_frame = ctk.CTkFrame(preview_frame)
        desc_frame.pack(fill="x", padx=5, pady=2)
        ctk.CTkLabel(desc_frame, text="描述:", width=60).pack(side="left", anchor="n")
        self.product_desc_text = ctk.CTkTextbox(desc_frame, height=80)
        self.product_desc_text.pack(side="left", padx=5, fill="x", expand=True)

        # 价格
        price_frame = ctk.CTkFrame(preview_frame)
        price_frame.pack(fill="x", padx=5, pady=2)
        ctk.CTkLabel(price_frame, text="价格:", width=60).pack(side="left")
        self.product_price_entry = ctk.CTkEntry(price_frame, width=100, placeholder_text="0.00")
        self.product_price_entry.pack(side="left", padx=5)

        ctk.CTkLabel(price_frame, text="原价:", width=50).pack(side="left")
        self.product_orig_price_entry = ctk.CTkEntry(price_frame, width=100, placeholder_text="0.00")
        self.product_orig_price_entry.pack(side="left", padx=5)

        # 类目和计价方式
        category_frame = ctk.CTkFrame(preview_frame)
        category_frame.pack(fill="x", padx=5, pady=2)

        ctk.CTkLabel(category_frame, text="类目:", width=60).pack(side="left")
        self.category_combo = ctk.CTkComboBox(
            category_frame,
            values=["其他技能服务", "市场调研服务", "软件/程序/网站开发", "其他服务", "office办公制作"],
            width=150
        )
        self.category_combo.pack(side="left", padx=5)
        self.category_combo.set("其他技能服务")

        ctk.CTkLabel(category_frame, text="计价:", width=50).pack(side="left")
        self.pricing_combo = ctk.CTkComboBox(
            category_frame,
            values=["元/次", "元/起", "元/时", "其他"],
            width=100
        )
        self.pricing_combo.pack(side="left", padx=5)
        self.pricing_combo.set("元/次")

        # 图片数量显示
        img_frame = ctk.CTkFrame(preview_frame)
        img_frame.pack(fill="x", padx=5, pady=2)
        ctk.CTkLabel(img_frame, text="图片:", width=60).pack(side="left")
        self.img_count_label = ctk.CTkLabel(img_frame, text="0 张图片")
        self.img_count_label.pack(side="left", padx=5)

        # 存储提取的商品信息
        self.extracted_product = None

    def _on_extract_product(self):
        """提取竞品信息"""
        url = self.product_url_entry.get().strip()
        if not url:
            self._log("请输入竞品商品链接")
            return

        if not self.browser_service or not self.browser_service.get_page():
            self._log("请先打开浏览器")
            return

        self._log(f"正在提取竞品信息: {url}")

        def extract():
            try:
                if not self.product_service:
                    self.product_service = ProductService(self.browser_service, self.config)

                product = self.product_service.extract_product_info(url)
                if product:
                    self.extracted_product = product
                    # 更新UI（需要在主线程中执行）
                    self.root.after(0, lambda: self._update_product_preview(product))
                    self._log(f"提取成功: {product.title}")
                else:
                    self._log("提取失败，请检查URL是否正确")
            except Exception as e:
                self._log(f"提取失败: {e}")

        threading.Thread(target=extract, daemon=True).start()

    def _update_product_preview(self, product):
        """更新商品预览"""
        # 清空并填充标题
        self.product_title_entry.delete(0, "end")
        self.product_title_entry.insert(0, product.title or "")

        # 清空并填充描述
        self.product_desc_text.delete("1.0", "end")
        self.product_desc_text.insert("1.0", product.description or "")

        # 填充价格
        self.product_price_entry.delete(0, "end")
        self.product_price_entry.insert(0, str(product.price) if product.price else "")

        self.product_orig_price_entry.delete(0, "end")
        self.product_orig_price_entry.insert(0, str(product.original_price) if product.original_price else "")

        # 更新图片数量
        img_count = len(product.image_urls) if product.image_urls else 0
        self.img_count_label.configure(text=f"{img_count} 张图片")

    def _on_copy_publish(self):
        """一键复制上架"""
        url = self.product_url_entry.get().strip()
        if not url:
            self._log("请输入竞品商品链接")
            return

        if not self.browser_service or not self.browser_service.get_page():
            self._log("请先打开浏览器")
            return

        self._log("开始一键复制上架...")

        def copy_publish():
            try:
                if not self.product_service:
                    self.product_service = ProductService(self.browser_service, self.config)

                success = self.product_service.copy_and_publish(url)
                if success:
                    self._log("商品信息已填写完成，请确认后点击发布")
                else:
                    self._log("复制上架失败")
            except Exception as e:
                self._log(f"复制上架失败: {e}")

        threading.Thread(target=copy_publish, daemon=True).start()

    def _on_open_publish_page(self):
        """打开发布页面"""
        if not self.browser_service or not self.browser_service.get_page():
            self._log("请先打开浏览器")
            return

        self._log("正在打开发布页面...")

        def open_page():
            try:
                if not self.product_service:
                    self.product_service = ProductService(self.browser_service, self.config)
                self.product_service.navigate_to_publish()
                self._log("发布页面已打开")
            except Exception as e:
                self._log(f"打开发布页面失败: {e}")

        threading.Thread(target=open_page, daemon=True).start()

    def _build_log_panel(self):
        """构建日志面板"""
        log_frame = ctk.CTkFrame(self.main_frame)
        log_frame.grid(row=3, column=0, sticky="nsew", padx=5, pady=5)

        log_header = ctk.CTkFrame(log_frame, fg_color="transparent")
        log_header.pack(fill="x", padx=5, pady=2)

        ctk.CTkLabel(
            log_header, 
            text="📋 运行日志", 
            font=("Arial", 12, "bold")
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            log_header,
            text="清空",
            command=self._clear_log,
            width=60,
            height=24,
            fg_color="#6c757d",
            hover_color="#5a6268"
        ).pack(side="right", padx=5)

        self.log_text = ctk.CTkTextbox(log_frame, height=180)
        self.log_text.pack(fill="both", expand=True, padx=5, pady=5)
        
        self.log_text.tag_config("info", foreground="#17a2b8")
        self.log_text.tag_config("success", foreground="#28a745")
        self.log_text.tag_config("warning", foreground="#ffc107")
        self.log_text.tag_config("error", foreground="#dc3545")

    def _clear_log(self):
        """清空日志"""
        self.log_text.delete("1.0", "end")

    def _log(self, message: str, level: str = "info"):
        """添加日志"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        level_prefix = {
            "info": "ℹ️",
            "success": "✅",
            "warning": "⚠️",
            "error": "❌"
        }
        prefix = level_prefix.get(level, "ℹ️")
        log_entry = f"[{timestamp}] {prefix} {message}\n"
        self.log_text.insert("end", log_entry)
        self.log_text.see("end")
        logger.info(message)

    def _update_stats(self):
        """更新统计显示"""
        self.msg_received_label.configure(text=f"📨 收到: {self.stats['messages_received']}")
        self.msg_replied_label.configure(text=f"💬 回复: {self.stats['messages_replied']}")
        self.products_label.configure(text=f"📦 发布: {self.stats['products_published']}")

    def _on_open_browser(self):
        """打开浏览器"""
        self._log("正在启动浏览器...", level="info")
        self.login_btn.configure(state="disabled")

        def start_browser():
            try:
                self.browser_service = BrowserService(self.config)
                self.browser_service.start_browser()
                self.browser_service.navigate_to_message()
                self._log("浏览器已启动，请完成登录", level="success")
                self.root.after(0, lambda: self.login_label.configure(text="| 登录: 请在浏览器中登录"))
                self.root.after(0, lambda: self.login_btn.configure(state="normal", text="🔄 重启浏览器"))
            except Exception as e:
                self._log(f"启动浏览器失败: {e}", level="error")
                self.root.after(0, lambda: self.login_btn.configure(state="normal"))

        threading.Thread(target=start_browser, daemon=True).start()

    def _on_start(self):
        """启动自动化任务（包含商品上架与自动回复）"""
        # 先获取用户选择的功能
        enable_publish = self.enable_publish_var.get()
        enable_reply = self.enable_reply_var.get()
        
        if not enable_publish and not enable_reply:
            self._log("请至少选择一项功能（商品上架或自动回复）", level="warning")
            return
        
        # 检查是否需要启动浏览器
        need_publish_browser = enable_publish and (not self.publish_browser or not self.publish_browser.get_page())
        need_message_browser = enable_reply and (not self.message_browser or not self.message_browser.get_page())
        
        if need_publish_browser or need_message_browser:
            self._log(f"正在按需启动浏览器（发布: {enable_publish}, 消息: {enable_reply}）...", level="info")
            
            def start_and_login():
                try:
                    username = self.config.get('login', {}).get('username')
                    password = self.config.get('login', {}).get('password')
                    
                    # 1. 只在需要时启动发布浏览器
                    if enable_publish:
                        if not self.publish_browser or not self.publish_browser.get_page():
                            self.root.after(0, lambda: self._log("🚀 启动发布浏览器 (9333)...", level="info"))
                            self.publish_browser = BrowserService(self.config, instance_name="publish", port=9333)
                            self.publish_browser.start_browser()
                            self.browser_service = self.publish_browser  # 兼容旧代码
                            self.root.after(0, lambda: self._log("✓ 发布浏览器已启动", level="success"))
                            
                            # 发布浏览器登录
                            self.root.after(0, lambda: self._log("正在尝试登录发布浏览器...", level="info"))
                            if self.publish_browser.ensure_login(username=username, password=password):
                                self.root.after(0, lambda: self._log("✓ 发布浏览器登录成功！", level="success"))
                                self.is_logged_in = True
                                
                                # 发布浏览器初始化3个标签页
                                self.root.after(0, lambda: self._log("正在初始化发布浏览器标签页...", level="info"))
                                try:
                                    from services.tab_manager import TabManager
                                    self.tab_manager = TabManager(self.publish_browser)
                                    self.tab_manager.initialize_tabs(skip_message_tab=True)
                                    self.root.after(0, lambda: self._log("✓ 发布浏览器标签页已初始化", level="success"))
                                except Exception as tab_err:
                                    self.root.after(0, lambda e=str(tab_err): self._log(f"⚠️ 标签页初始化失败: {e}", level="warning"))
                            else:
                                self.root.after(0, lambda: self._log("❌ 发布浏览器登录失败", level="error"))
                                self.root.after(0, lambda: self.start_btn.configure(state="normal"))
                                return
                    
                    # 2. 只在需要时启动消息浏览器
                    if enable_reply:
                        if not self.message_browser or not self.message_browser.get_page():
                            self.root.after(0, lambda: self._log("💬 启动消息浏览器 (9334)...", level="info"))
                            self.message_browser = BrowserService(self.config, instance_name="message", port=9334)
                            self.message_browser.start_browser()
                            self.root.after(0, lambda: self._log("✓ 消息浏览器已启动", level="success"))
                            
                            # 消息浏览器登录
                            self.root.after(0, lambda: self._log("正在尝试登录消息浏览器...", level="info"))
                            if self.message_browser.ensure_login(username=username, password=password):
                                self.root.after(0, lambda: self._log("✓ 消息浏览器登录成功！", level="success"))
                                self.is_logged_in = True
                                
                                # 消息浏览器导航到消息页
                                self.root.after(0, lambda: self._log("导航消息浏览器到消息页...", level="info"))
                                try:
                                    self.message_browser.navigate_to_message()
                                    self.root.after(0, lambda: self._log("✓ 消息浏览器已就绪", level="success"))
                                except Exception as msg_err:
                                    self.root.after(0, lambda e=str(msg_err): self._log(f"⚠️ 消息浏览器导航失败: {e}", level="warning"))
                            else:
                                self.root.after(0, lambda: self._log("⚠️ 消息浏览器登录失败，自动回复可能不工作", level="warning"))
                    
                    self.root.after(0, lambda: self.login_label.configure(text="| 登录: 已登录"))
                    
                    # 登录成功后，继续执行任务启动
                    self.root.after(100, self._start_tasks)
                        
                except Exception as e:
                    self.root.after(0, lambda err=str(e): self._log(f"❌ 启动失败: {err}", level="error"))
                    self.root.after(0, lambda: self.start_btn.configure(state="normal"))
            
            # 禁用启动按钮，防止重复点击
            self.start_btn.configure(state="disabled")
            threading.Thread(target=start_and_login, daemon=True).start()
            return
        
        # 浏览器已启动，直接开始任务
        self._start_tasks()
    
    def _start_tasks(self):

        # 获取配置参数
        enable_publish = self.enable_publish_var.get()
        enable_reply = self.enable_reply_var.get()
        
        # 解析关键词
        raw_keywords = self.search_keywords_entry.get().strip()
        keywords = []
        if raw_keywords:
            # 支持 ; 和 / 作为分隔符
            import re
            parts = re.split(r'[;/]', raw_keywords)
            keywords = [k.strip() for k in parts if k.strip()]
        
        # 获取数量
        try:
            publish_count = int(self.publish_count_entry.get().strip())
            if publish_count < 1: publish_count = 20
        except ValueError:
            publish_count = 20

        if not enable_publish and not enable_reply:
            self._log("请至少选择一项功能（商品上架或自动回复）", level="warning")
            return

        self._log("正在启动自动化任务...", level="info")
        self._log(f"配置: 上架={enable_publish}, 回复={enable_reply}, 数量={publish_count}", level="info")
        if enable_publish and keywords:
            self._log(f"🔍 搜索关键词列表: {keywords}", level="info")

        # 初始化服务（双浏览器架构）
        # 消息服务使用 message_browser
        target_message_browser = self.message_browser if self.message_browser else self.browser_service
        
        # 强制刷新服务（如果浏览器实例变了）
        if not self.message_service or self.message_service.browser != target_message_browser:
            self._log("正在初始化/更新消息服务...", level="info")
            self.message_service = MessageService(target_message_browser, self.config)
        
        if not self.reply_service:
            self.reply_service = ReplyService(self.config)
            
        if not self.notification_service:
            self.notification_service = NotificationService(self.config)
        
        # 商品服务使用 publish_browser
        target_publish_browser = self.publish_browser if self.publish_browser else self.browser_service
        
        # 强制刷新服务（如果浏览器实例变了）
        if not self.product_service or self.product_service.browser != target_publish_browser:
            self._log("正在初始化/更新商品服务...", level="info")
            self.product_service = ProductService(target_publish_browser, self.config, self.tab_manager)
            
        self.scheduler = TaskScheduler(self.config)

        # 更新AI配置
        provider = self.provider_var.get()
        # 切换到选定的提供商（包含api_url, api_key, model等配置）
        self.reply_service.switch_provider(provider)


        def run_publish_task():
            if enable_publish:
                if not keywords:
                    self.root.after(0, lambda: self._log("⚠️ 未设置搜索关键词，跳过商品上架", level="warning"))
                else:
                    self.root.after(0, lambda: self._log("📦 开始执行商品批量上架流程...", level="info"))
                    try:
                        all_products = []
                        seen_urls = set()
                        
                        for keyword in keywords:
                            if not self.is_running: break
                            if len(all_products) >= publish_count: break
                            
                            self.root.after(0, lambda k=keyword: self._log(f"🔍 搜索关键词: {k}", level="info"))
                            product_urls = self.product_service.search_products(keyword, max_results=10)
                            
                            for url in product_urls:
                                if not self.is_running: break
                                if len(all_products) >= publish_count: break
                                if url in seen_urls: continue
                                seen_urls.add(url)

                                # 查持久化记录，已发布过的跳过(避免重复上架)
                                if self.product_service.is_already_published(url):
                                    self.root.after(0, lambda u=url: self._log(f"  - 跳过: 已发布过 {u}", level="info"))
                                    continue

                                self.root.after(0, lambda u=url: self._log(f"📥 提取商品: {u}", level="info"))
                                product_info = self.product_service.extract_product_info(url)
                                
                                if product_info and product_info.title:
                                    if product_info.want_count > 0:
                                        all_products.append(product_info)
                                    else:
                                        self.root.after(0, lambda: self._log("  - 跳过: 想要数为0", level="info"))
                                
                                time.sleep(random.uniform(1, 2))  # 优化：2-4s->1-2s
                        
                        if not self.is_running: return

                        if all_products:
                            self.root.after(0, lambda c=len(all_products): self._log(f"✅ 成功提取 {c} 个有效竞品，开始发布...", level="success"))
                            
                            success_count = 0
                            for i, product in enumerate(all_products):
                                if not self.is_running: break
                                if i >= publish_count: break
                                
                                self.root.after(0, lambda idx=i+1: self._log(f"🚀 [发布 {idx}/{len(all_products)}] {product.title[:20]}...", level="info"))
                                
                                # 价格调整
                                if product.price:
                                    product.price = round(product.price * 0.95, 2)
                                
                                # ✅ 修复BUG：下载图片到本地
                                if product.image_urls and not product.local_images:
                                    self.root.after(0, lambda: self._log(f"  📷 下载图片({len(product.image_urls)}张)...", level="info"))
                                    try:
                                        product.local_images = self.product_service.download_images(product.image_urls)
                                        if product.local_images:
                                            self.root.after(0, lambda cnt=len(product.local_images): self._log(f"  ✓ 图片下载成功({cnt}张)", level="success"))
                                        else:
                                            self.root.after(0, lambda: self._log("  ⚠️ 图片下载失败", level="warning"))
                                    except Exception as img_err:
                                        self.root.after(0, lambda e=str(img_err): self._log(f"  ❌ 图片下载出错: {e}", level="error"))
                                
                                # 发布商品
                                if self.product_service.publish_product(product):
                                    success_count += 1
                                    self.stats['products_published'] += 1
                                    # 记录已发布，防止下次重复上架
                                    try:
                                        self.product_service._save_published_record(
                                            getattr(product, 'source_url', '') or '', product.title)
                                    except Exception:
                                        pass
                                    self.root.after(0, self._update_stats)
                                    self.root.after(0, lambda: self._log("✅ 发布成功", level="success"))
                                else:
                                    self.root.after(0, lambda: self._log("❌ 发布失败", level="error"))
                                
                                time.sleep(random.uniform(2, 4))  # 优化：5-10s->2-4s
                            
                            self.root.after(0, lambda s=success_count: self._log(f"🏁 批量上架完成，成功发布 {s} 个商品", level="success"))
                        else:
                            self.root.after(0, lambda: self._log("⚠️ 未提取到符合条件的竞品", level="warning"))

                    except Exception as e:
                        self.root.after(0, lambda err=str(e): self._log(f"❌ 批量上架流程出错: {err}", level="error"))
                        logger.exception(e)
            
            self.root.after(0, lambda: self._log("✨ 批量上架线程已结束", level="info"))
            if not enable_reply and self.is_running:
                self.root.after(0, self._on_stop)

        self.is_running = True
        self.stats['start_time'] = time.time()
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.status_label.configure(text="运行中")
        self.status_indicator.configure(text_color="#28a745")
        
        if self.notification_service.is_enabled():
            self.notification_service.send_startup_notice(mode="GUI任务")

        import random
        if enable_publish:
            threading.Thread(target=run_publish_task, daemon=True).start()

        # ✅ 只在勾选"自动回复"时启动消息轮询
        # ✅ 只在勾选"自动回复"时启动消息轮询 (使用 MessageReplyHandler v6)
        if enable_reply:
            self._log("🤖 启动自动回复监控 (Handler v6)...", level="info")
            
            # 初始化并启动新处理器
            if not self.message_reply_handler:
                self.message_reply_handler = MessageReplyHandler(
                    browser_service=self.message_browser if self.message_browser else self.browser_service,
                    message_service=self.message_service,
                    reply_service=self.reply_service,
                    config=self.config
                )
            
            self.message_reply_handler.start()
            self._log("✅ 自动回复服务已启动 (v6 引擎)", level="success")

    def _on_stop(self):
        """停止自动回复"""
        if self.message_reply_handler:
            self.message_reply_handler.stop()
            self.message_reply_handler = None
            
        if self.scheduler:
            self.scheduler.stop()

        self.is_running = False
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.status_label.configure(text="已停止")
        self.status_indicator.configure(text_color="#6c757d")
        self._log("自动回复已停止", level="info")

        if self.notification_service and self.notification_service.is_enabled():
            self.notification_service.send_shutdown_notice("用户手动停止")

    def _poll_messages(self):
        """轮询消息（双浏览器架构：使用独立的 message_browser）"""
        try:
            # 双浏览器架构下，message_service 已绑定到独立的 message_browser
            # 无需再切换标签页

            # 获取所有联系人列表，然后过滤出未读的
            all_contacts = self.message_service.get_contact_list()
            contacts = [c for c in all_contacts if c.get('has_unread', False)]

            # ✅ 记录未读数量，便于调试
            if contacts:
                self._log(f"🔴 发现 {len(contacts)} 个未读联系人，开始依次处理...", level="info")
            else:
                logger.debug("本轮轮询无未读消息")
                return  # 没有未读消息，提前返回

            # ✅ 依次处理每个未读联系人（确保循环不会提前退出）
            for idx, contact in enumerate(contacts, 1):
                name = contact.get('name', '未知')
                self._log(f"[{idx}/{len(contacts)}] 处理未读消息: {name}", level="info")
                self.stats['messages_received'] += 1
                self._update_stats()

                # ✅ 检查点击是否成功
                click_success = self.message_service.click_contact(contact)
                if not click_success:
                    self._log(f"⚠️ 点击联系人 {name} 失败，跳过此联系人", level="warning")
                    continue  # 继续处理下一个联系人，不要 break

                # 获取买家最新消息
                buyer_msg = self.message_service.get_latest_buyer_message()
                if not buyer_msg:
                    self._log(f"⚠️ 未获取到 {name} 的买家消息，可能是图片/表情消息", level="warning")
                    continue  # 继续处理下一个联系人

                # ✅ 防止重复回复：检查该消息是否已处理
                msg_id = self.message_service.generate_message_id(name, buyer_msg)
                if self.message_service.is_processed(msg_id):
                    self._log(f"消息已处理过，跳过: {buyer_msg[:30]}...", level="info")
                    continue  # 继续处理下一个联系人

                self._log(f"买家消息: {buyer_msg[:50]}...", level="info")

                # 检查是否需要转人工
                if self.reply_service.should_transfer_to_human(buyer_msg):
                    self._log(f"需要转人工处理: {name}", level="warning")
                    if self.notification_service:
                        self.notification_service.send_transfer_notice(name, buyer_msg, "检测到转人工关键词")
                    # 即使转人工也标记为已处理，避免重复通知
                    self.message_service.mark_as_processed(msg_id)
                    continue  # 继续处理下一个联系人

                # ✅ 两步回复逻辑（强制执行，不跳过）：
                # 步骤1: 先发送快速话术（立即响应）
                quick_reply = self.config.get('reply', {}).get('quick_reply')
                if quick_reply:
                    send_success = self.message_service.send_message(quick_reply)
                    if send_success:
                        self._log(f"[第1条] 快速话术已发送: {quick_reply[:30]}...", level="success")
                        self.stats['messages_replied'] += 1
                        self._update_stats()
                    else:
                        self._log(f"⚠️ 快速话术发送失败", level="warning")

                # 步骤2: 查询知识库或调用AI（第二条回复）
                # 获取完整聊天历史，转换为 AI 需要的 messages 格式
                chat_history = self.message_service.get_chat_messages()
                context = []
                for msg in chat_history[:-1]:  # 排除最后一条（就是当前的 buyer_msg）
                    role = "assistant" if msg.get('is_self', False) else "user"
                    content = msg.get('content', '')
                    if content:
                        context.append({"role": role, "content": content})

                # 限制上下文长度（最多保留最近10条历史消息）
                if len(context) > 10:
                    context = context[-10:]

                logger.debug(f"聊天上下文: {len(context)} 条历史消息")

                # 调用知识库/AI生成第二条回复
                second_reply = self.reply_service.generate_reply_smart(buyer_msg, context=context)
                if second_reply and second_reply != quick_reply:
                    send_success = self.message_service.send_message(second_reply)
                    if send_success:
                        self.stats['messages_replied'] += 1
                        self._update_stats()
                        self._log(f"[第2条] 知识库/AI回复: {second_reply[:50]}...", level="success")
                    else:
                        self._log(f"⚠️ 智能回复发送失败", level="warning")

                # ✅ 标记消息为已处理
                self.message_service.mark_as_processed(msg_id)
                self._log(f"✅ 完成处理: {name}", level="success")

            # ✅ 所有未读处理完成
            self._log(f"🏁 本轮轮询完成，共处理 {len(contacts)} 个未读联系人", level="info")

        except Exception as e:
            self._log(f"轮询消息时发生错误: {e}", level="error")
            self.stats['errors'] += 1
            logger.exception(e)

    def _on_save_config(self):
        """保存配置"""
        self.config['ai_service']['provider'] = self.provider_var.get()
        
        self.config['ai_service']['providers']['doubao']['api_key'] = self.doubao_key_entry.get()
        self.config['ai_service']['providers']['doubao']['model'] = self.doubao_model_entry.get()
        
        self.config['ai_service']['providers']['deepseek']['api_key'] = self.deepseek_key_entry.get()
        self.config['ai_service']['providers']['deepseek']['model'] = self.deepseek_model_combo.get()
        
        self.config['feishu']['webhook_url'] = self.webhook_entry.get()
        
        self.config['reply']['auto_reply_enabled'] = self.auto_reply_var.get()
        self.config['reply']['my_name'] = self.my_name_entry.get().strip()
        self.config['reply']['random_delay_min'] = int(self.delay_min_entry.get() or 2)
        self.config['reply']['random_delay_max'] = int(self.delay_max_entry.get() or 6)
        self.config['reply']['transfer_keywords'] = [k.strip() for k in self.keywords_entry.get().split(',') if k.strip()]
        self.config['reply']['system_prompt'] = self.prompt_text.get("1.0", "end").strip()

        if self.config_path:
            try:
                with open(self.config_path, 'w', encoding='utf-8') as f:
                    json.dump(self.config, f, ensure_ascii=False, indent=2)
                self._log("配置已保存到文件", level="success")
            except Exception as e:
                self._log(f"保存配置文件失败: {e}", level="error")
        else:
            self._log("配置已更新（仅内存）", level="info")

        if self.reply_service:
            provider = self.provider_var.get()
            # switch_provider 会按 self.config 重载该 provider 的 api_url/api_key/model
            self.reply_service.config = self.config
            self.reply_service.switch_provider(provider)

        if self.notification_service:
            # NotificationService 无 setter，用更新后的 config 重新初始化
            self.config.setdefault('feishu', {})['webhook_url'] = self.webhook_entry.get().strip()
            from services.notification_service import NotificationService
            self.notification_service = NotificationService(self.config)

    def run(self):
        """运行应用"""
        self._log("闲鱼RPA系统已启动", level="success")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.mainloop()

    def on_close(self):
        """关闭应用"""
        if self.is_running:
            self._on_stop()
        if self.browser_service:
            try:
                self.browser_service.close_browser()
            except Exception:
                pass
        self.root.destroy()


def create_app(config_path: str = None):
    """创建应用实例"""
    if config_path is None:
        config_path = Path(__file__).parent.parent / "config.json"
    else:
        config_path = Path(config_path)
    
    if config_path.exists():
        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
    else:
        config = {}
    
    return XianyuRPAApp(config, config_path)


if __name__ == "__main__":
    try:
        # 配置日志
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            handlers=[
                logging.StreamHandler(),
                logging.FileHandler("app.log", encoding='utf-8')
            ]
        )
        
        # 确定配置文件路径 (项目根目录下的 config.json)
        # src/gui/app.py -> src/gui -> src -> root
        root_dir = Path(__file__).resolve().parent.parent.parent
        config_path = root_dir / "config.json"
        
        if not config_path.exists():
            # 尝试在当前目录查找
            if Path("config.json").exists():
                config_path = Path("config.json")
        
        logger.info(f"Loading config from: {config_path}")
        
        app = create_app(str(config_path))
        app.run()
        
    except Exception as e:
        logger.exception("GUI启动失败")
        print(f"Error starting GUI: {e}")
