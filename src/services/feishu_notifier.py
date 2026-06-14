# -*- coding: utf-8 -*-
import requests
import logging
from typing import Dict, Optional

logger = logging.getLogger(__name__)

class FeishuNotifier:
    """飞书通知服务"""
    
    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url

    def send_text(self, text: str) -> bool:
        """发送纯文本通知"""
        if not self.webhook_url:
            logger.warning("未配置飞书 Webhook URL，跳过通知")
            return False

        try:
            payload = {
                "msg_type": "text",
                "content": {
                    "text": text
                }
            }
            response = requests.post(self.webhook_url, json=payload, timeout=5)
            if response.status_code == 200:
                logger.debug("✅ 飞书通知发送成功")
                return True
            else:
                logger.error(f"❌ 飞书通知发送失败: {response.text}")
                return False
        except Exception as e:
            logger.error(f"❌ 飞书通知发送异常: {e}")
            return False

    def send_error_card(self, contact: str, error_type: str, message: str) -> bool:
        """发送错误报警卡片"""
        content = (
            f"⚠️ **闲鱼RPA 报警**\n"
            f"👤 **联系人**: {contact}\n"
            f"🚫 **错误类型**: {error_type}\n"
            f"📝 **详情**: {message}"
        )
        return self.send_text(content)
