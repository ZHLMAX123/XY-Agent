#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
轻量级AI意图分类服务

使用 doubao-lite 模型进行意图识别，替代纯关键词匹配
"""

import logging
import requests
from typing import Optional, Dict, List

logger = logging.getLogger(__name__)


class IntentClassifier:
    """意图分类器 - 使用轻量级AI模型"""

    INTENT_CATEGORIES = {
        "greeting": "问候",
        "price": "价格",
        "consultation": "咨询",
        "complaint": "投诉",
        "order": "订单",
        "other": "其他"
    }

    SYSTEM_PROMPT = """你是一个意图分类器。请将用户输入归类到以下5个类别之一：

1. greeting - 问候类：打招呼、你好、在吗等
2. price - 价格类：询问价格、多少钱、能否便宜等
3. consultation - 咨询类：询问商品详情、功能、使用方法等
4. complaint - 投诉类：不满、投诉、质量问题、退款等
5. order - 订单类：下单、购买、支付、发货等
6. other - 其他类：无法归入上述类别的情况

请直接返回分类结果，只输出类别名称（greeting/price/consultation/complaint/order/other），不要有任何其他文字。"""

    def __init__(self, config: dict):
        self.config = config

        ai_config = config.get('ai_service', {})
        provider = ai_config.get('provider', 'doubao')
        providers = ai_config.get('providers', {})

        provider_config = providers.get(provider, {})
        self.api_url = provider_config.get('api_url')
        self.api_key = provider_config.get('api_key')

        lite_model = provider_config.get('lite_model', 'doubao-lite-1-32k')
        self.model = lite_model

    def classify(self, message: str) -> Optional[str]:
        """
        对消息进行意图分类

        Args:
            message: 用户消息

        Returns:
            意图类别
        """
        if not self.api_key:
            logger.error("API Key未配置，无法进行意图分类")
            return None

        if not message or not message.strip():
            return "other"

        try:
            payload = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": self.SYSTEM_PROMPT},
                    {"role": "user", "content": message}
                ],
                "temperature": 0.3,
                "max_tokens": 10
            }

            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}"
            }

            logger.debug(f"调用意图分类API，输入: {message[:50]}...")

            response = requests.post(
                self.api_url,
                json=payload,
                headers=headers,
                timeout=30
            )

            if response.status_code == 200:
                result = response.json()
                choices = result.get('choices', [])

                if choices:
                    intent = choices[0].get('message', {}).get('content', '').strip().lower()

                    if intent in self.INTENT_CATEGORIES:
                        category_name = self.INTENT_CATEGORIES[intent]
                        logger.info(f"意图分类结果: {intent} ({category_name})")
                        return intent
                    else:
                        logger.warning(f"API返回未知的意图类别: {intent}，归类为other")
                        return "other"
                else:
                    logger.error("API返回结果中没有choices")
                    return None
            else:
                logger.error(f"API调用失败: {response.status_code} - {response.text}")
                return None

        except requests.exceptions.Timeout:
            logger.error("意图分类API调用超时")
            return None
        except Exception as e:
            logger.error(f"意图分类出错: {e}")
            return None

    def classify_with_fallback(self, message: str) -> str:
        """
        带有降级机制的意图分类
        如果AI分类失败，使用关键词匹配作为降级方案

        Args:
            message: 用户消息

        Returns:
            意图类别
        """
        ai_intent = self.classify(message)

        if ai_intent:
            return ai_intent

        logger.info("AI意图分类失败，使用关键词匹配降级方案")
        return self._keyword_fallback(message)

    def _keyword_fallback(self, message: str) -> str:
        """
        关键词匹配降级方案

        Args:
            message: 用户消息

        Returns:
            意图类别
        """
        message_lower = message.lower()

        greeting_keywords = ['你好', '在吗', '在么', 'hello', 'hi', '早上好', '下午好', '晚上好']
        price_keywords = ['价格', '多少钱', '贵', '便宜', '折扣', '优惠', '便宜点', '多少钱']
        consultation_keywords = ['怎么样', '详细', '功能', '使用', '怎么用', '介绍', '了解', '咨询']
        complaint_keywords = ['投诉', '退款', '质量', '问题', '不满', '垃圾', '骗子', '差', '慢']
        order_keywords = ['买', '下单', '拍', '支付', '发货', '订单', '怎么买', '购买']

        if any(kw in message for kw in greeting_keywords):
            return "greeting"
        elif any(kw in message for kw in price_keywords):
            return "price"
        elif any(kw in message for kw in consultation_keywords):
            return "consultation"
        elif any(kw in message for kw in complaint_keywords):
            return "complaint"
        elif any(kw in message for kw in order_keywords):
            return "order"
        else:
            return "other"

    def get_intent_description(self, intent: str) -> str:
        """
        获取意图类别的中文描述

        Args:
            intent: 意图类别

        Returns:
            中文描述
        """
        return self.INTENT_CATEGORIES.get(intent, "未知")

    def batch_classify(self, messages: List[str]) -> List[Optional[str]]:
        """
        批量分类意图

        Args:
            messages: 消息列表

        Returns:
            意图类别列表
        """
        results = []
        for message in messages:
            result = self.classify_with_fallback(message)
            results.append(result)
        return results
