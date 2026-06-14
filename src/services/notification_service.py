# -*- coding: utf-8 -*-
"""
增强通知服务 (NotificationService)
支持飞书 Interactive 卡片，含多种样式

依赖: requests
"""

import logging
import requests
from typing import Optional, List

logger = logging.getLogger(__name__)


class NotificationService:
    """增强飞书通知服务 - 支持 Interactive 卡片"""

    # card_type -> 飞书模板颜色映射
    TEMPLATE_MAP = {
        'info': 'blue',       # 日常日志
        'success': 'green',   # 引流成功
        'risk': 'red',        # 高危报警/转人工
        'warning': 'orange',  # 警告
    }

    def __init__(self, config: dict):
        """
        初始化通知服务
        
        Args:
            config: 配置字典，需包含 feishu.webhook_url
        """
        self.config = config
        self.webhook_url = config.get('feishu', {}).get('webhook_url', '')
        
        # 统计
        self.sent_count = 0
        self.failed_count = 0
        
        if not self.webhook_url:
            logger.warning("⚠️ 飞书 Webhook URL 未配置，通知功能将不可用")

    def is_enabled(self) -> bool:
        """是否已启用飞书通知（配置了 webhook 即视为启用）"""
        return bool(self.webhook_url)

    def send_text(self, text: str) -> bool:
        """
        发送纯文本通知（向后兼容）
        
        Args:
            text: 文本内容
            
        Returns:
            是否发送成功
        """
        if not self.webhook_url:
            logger.warning("未配置飞书 Webhook URL，跳过通知")
            return False

        try:
            payload = {
                "msg_type": "text",
                "content": {"text": text}
            }
            response = requests.post(self.webhook_url, json=payload, timeout=5)
            
            if response.status_code == 200:
                self.sent_count += 1
                logger.debug("✅ 飞书文本通知发送成功")
                return True
            else:
                self.failed_count += 1
                logger.error(f"❌ 飞书通知发送失败: {response.text}")
                return False
        except Exception as e:
            self.failed_count += 1
            logger.error(f"❌ 飞书通知发送异常: {e}")
            return False

    def send_card(
        self,
        title: str,
        content: str,
        card_type: str = "info",
        buttons: Optional[List[dict]] = None
    ) -> bool:
        """
        发送 Interactive 卡片通知
        
        Args:
            title: 卡片标题
            content: 卡片内容（支持 lark_md 语法）
            card_type: 卡片类型 (info/success/risk/warning)
            buttons: 可选按钮列表 [{"text": "按钮文字", "url": "跳转链接"}]
            
        Returns:
            是否发送成功
        """
        if not self.webhook_url:
            logger.warning("未配置飞书 Webhook URL，跳过通知")
            return False

        try:
            template = self.TEMPLATE_MAP.get(card_type, 'blue')
            
            # 构建 elements
            elements = [
                {
                    "tag": "div",
                    "text": {
                        "content": content,
                        "tag": "lark_md"
                    }
                }
            ]
            
            # 添加按钮
            if buttons:
                button_elements = []
                for btn in buttons:
                    button_elements.append({
                        "tag": "button",
                        "text": {
                            "content": btn.get("text", "点击"),
                            "tag": "plain_text"
                        },
                        "type": "primary",
                        "url": btn.get("url", "")
                    })
                elements.append({
                    "tag": "action",
                    "actions": button_elements
                })
            
            # 构建 payload
            payload = {
                "msg_type": "interactive",
                "card": {
                    "header": {
                        "template": template,
                        "title": {
                            "content": title,
                            "tag": "plain_text"
                        }
                    },
                    "elements": elements
                }
            }
            
            logger.info(f"📨 发送飞书卡片: {title} ({card_type})")
            response = requests.post(self.webhook_url, json=payload, timeout=5)
            
            if response.status_code == 200:
                result = response.json()
                if result.get('code') == 0 or result.get('StatusCode') == 0:
                    self.sent_count += 1
                    logger.info("✅ 飞书卡片发送成功")
                    return True
                else:
                    self.failed_count += 1
                    logger.error(f"❌ 飞书卡片发送失败: {result}")
                    return False
            else:
                self.failed_count += 1
                logger.error(f"❌ 飞书卡片发送失败: {response.status_code} - {response.text}")
                return False
                
        except Exception as e:
            self.failed_count += 1
            logger.error(f"❌ 飞书卡片发送异常: {e}")
            return False

    # ========== 便捷方法 ==========
    
    def send_startup_notice(self, mode: str = "normal") -> bool:
        """发送启动通知"""
        return self.send_card(
            title="🚀 闲鱼RPA 已启动",
            content=f"**运行模式**: {mode}\n**状态**: 正常运行中",
            card_type="info"
        )

    def send_shutdown_notice(self, reason: str = "normal") -> bool:
        """发送停止通知"""
        return self.send_card(
            title="🛑 闲鱼RPA 已停止",
            content=f"**原因**: {reason}\n**状态**: 已停止",
            card_type="info"
        )

    def send_new_message_notice(
        self,
        contact_name: str,
        message: str,
        intent: str = ""
    ) -> bool:
        """发送新消息通知"""
        content = f"**用户**: {contact_name}\n**消息**: {message}"
        if intent:
            content += f"\n**意图**: {intent}"
        return self.send_card(
            title="💬 新消息",
            content=content,
            card_type="info"
        )

    def send_transfer_notice(
        self,
        contact_name: str,
        message: str,
        reason: str = ""
    ) -> bool:
        """发送转人工通知"""
        content = f"**用户**: {contact_name}\n**消息**: {message}"
        if reason:
            content += f"\n**原因**: {reason}"
        return self.send_card(
            title="🚨 需要人工介入",
            content=content,
            card_type="risk"
        )

    def send_publish_result(
        self,
        success_count: int,
        fail_count: int,
        failed_items: Optional[List[str]] = None
    ) -> bool:
        """发送发布结果通知"""
        content = f"**成功**: {success_count} 件\n**失败**: {fail_count} 件"
        if failed_items:
            content += "\n\n**失败详情**:\n" + "\n".join(f"- {item}" for item in failed_items[:5])
        
        card_type = "success" if fail_count == 0 else "warning"
        return self.send_card(
            title="📦 发布结果",
            content=content,
            card_type=card_type
        )

    def send_daily_report(self, stats: dict) -> bool:
        """发送日报"""
        content = (
            f"**消息收到**: {stats.get('messages_received', 0)} 条\n"
            f"**自动回复**: {stats.get('messages_replied', 0)} 条\n"
            f"**发布商品**: {stats.get('products_published', 0)} 件\n"
            f"**平均响应**: {stats.get('avg_reply_time', 0):.1f} 秒\n"
            f"**转人工**: {stats.get('transfer_count', 0)} 次\n"
            f"**错误**: {stats.get('errors', 0)} 次"
        )
        return self.send_card(
            title="📊 今日运营日报",
            content=content,
            card_type="info"
        )

    def send_error_notice(self, error_msg: str, error_type: str = "") -> bool:
        """发送错误通知"""
        content = f"**类型**: {error_type}\n**详情**: {error_msg}" if error_type else error_msg
        return self.send_card(
            title="❌ 运行异常",
            content=content,
            card_type="risk"
        )

    def test_connection(self) -> bool:
        """测试连接"""
        return self.send_text("✅ 飞书通知连接测试成功")

    def get_stats(self) -> dict:
        """获取统计信息"""
        return {
            "enabled": bool(self.webhook_url),
            "webhook_configured": bool(self.webhook_url),
            "sent_count": self.sent_count,
            "failed_count": self.failed_count
        }
