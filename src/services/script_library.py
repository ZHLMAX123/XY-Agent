#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""话术库服务 - 根据意图类别定制回复模板"""

import random
import logging
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


class ScriptLibrary:
    """话术库服务"""

    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {}
        self._load_default_scripts()

    def _load_default_scripts(self):
        """加载默认话术模板"""
        self.scripts = {
            "greeting": {
                "description": "问候类消息",
                "templates": [
                    "你好呀～请问有什么可以帮到您的呢？😊",
                    "嗨，您好！有什么需要咨询的吗？",
                    "您好～感谢关注，请问有什么需要了解的？",
                    "Hi~ 在的呢，请问有什么需要帮忙的吗？",
                    "你好，感谢咨询！请问想了解什么呢？😄"
                ],
                "keywords": ["你好", "在吗", "在不在", "hello", "hi", "嗨", "您好"]
            },
            
            "price": {
                "description": "价格咨询",
                "templates": [
                    "亲，价格都是明码标价哦～具体要看您的需求，可以详细说说吗？",
                    "价格要根据具体内容来定哦，麻烦您说下详细需求，我给您报个准确的价～",
                    "嗯嗯，价格主要看工作量，您可以发下具体要求，我来评估一下～",
                    "亲爱的，费用是按实际情况来算的，方便发下您的需求吗？",
                    "报价需要看具体内容哦～您把需求发过来，我尽快给您答复！"
                ],
                "keywords": ["多少钱", "价格", "费用", "报价", "收费", "优惠", "便宜", "打折"]
            },
            
            "consultation": {
                "description": "服务咨询",
                "templates": [
                    "好的，关于这个问题我来详细跟您说下～",
                    "嗯嗯，这个没问题的，我们可以做～您具体需求是什么呢？",
                    "可以的呢！您方便说下具体想要的效果吗？",
                    "这个我们专业做的哦，您可以放心～需要详细了解哪方面呢？",
                    "没问题，可以做的～您把详细要求发我看看？"
                ],
                "keywords": ["怎么做", "可以吗", "能做吗", "介绍", "详细", "说明", "了解"]
            },
            
            "order": {
                "description": "下单意向",
                "templates": [
                    "太好啦！您可以直接拍下链接哦，有问题随时问我～",
                    "好的呢，感谢信任！直接下单就行，我这边马上安排～",
                    "收到！您下单后我立刻开始处理，有任何问题随时沟通～",
                    "OK！您拍下后发我具体要求，我优先给您安排～",
                    "好嘞！下单后把资料发我，我尽快给您处理～😊"
                ],
                "keywords": ["下单", "购买", "拍", "付款", "买", "要了", "成交"]
            },
            
            "delivery": {
                "description": "交付进度",
                "templates": [
                    "您好，正在处理中哦，预计XX时间可以交付，请耐心等待～",
                    "在做啦！大概还需要XX时间，完成后第一时间发您～",
                    "收到，正在加紧处理，很快就好，稍等哦～",
                    "放心，已经在做了，做好立刻发您！",
                    "您的订单正在处理中，预计很快就能完成，请稍候～"
                ],
                "keywords": ["什么时候", "多久", "进度", "交付", "完成", "发货", "好了吗"]
            },
            
            "quality": {
                "description": "质量保证",
                "templates": [
                    "放心哦，我们做了很多类似的案例，质量有保证的！",
                    "可以的，售后有保障，不满意可以修改～",
                    "品质您放心，有问题我们负责到底！",
                    "我们专业做这个的，质量绝对有保证哦～",
                    "嗯嗯，支持售后修改，直到您满意为止！"
                ],
                "keywords": ["质量", "保证", "售后", "修改", "保障", "靠谱"]
            },
            
            "thanks": {
                "description": "感谢类",
                "templates": [
                    "不客气哦，有问题随时找我～😊",
                    "应该的！期待为您服务～",
                    "不用谢，有需要随时联系！",
                    "客气啦，祝您生活愉快！",
                    "嗯嗯好的，感谢您的信任！有需要再来哦～"
                ],
                "keywords": ["谢谢", "感谢", "多谢", "thanks"]
            },
            
            "other": {
                "description": "其他消息",
                "templates": [
                    "好的，收到您的消息了～请问具体有什么需要帮助的呢？",
                    "嗯嗯，您可以详细说下需求，我来看看能不能帮到您～",
                    "收到！麻烦您说详细点，我好给您准确的答复～",
                    "OK，请问您具体想了解什么呢？",
                    "好的，请说，我在听～"
                ],
                "keywords": []
            }
        }

        self.human_touches = [
            "～", "哦", "呢", "啦", "嗯嗯", "好的", "OK", 
            "😊", "😄", "👌", "🙏"
        ]

    def get_template(self, intent: str) -> str:
        """根据意图获取随机话术模板"""
        if intent not in self.scripts:
            intent = "other"
        
        templates = self.scripts[intent]["templates"]
        return random.choice(templates)

    def get_all_intents(self) -> List[str]:
        """获取所有意图类别"""
        return list(self.scripts.keys())

    def get_intent_info(self, intent: str) -> Optional[Dict]:
        """获取意图详情"""
        return self.scripts.get(intent)

    def detect_intent_by_keywords(self, message: str) -> str:
        """通过关键词检测意图（降级方案）"""
        message_lower = message.lower()
        
        for intent, data in self.scripts.items():
            for keyword in data.get("keywords", []):
                if keyword in message_lower:
                    return intent
        
        return "other"

    def add_human_touch(self, text: str) -> str:
        """为回复添加真人味"""
        if not text.endswith(tuple(self.human_touches)):
            suffix = random.choice(["～", "哦～", "呢～", ""])
            text = text.rstrip("。.") + suffix
        return text

    def customize_template(self, template: str, variables: Dict[str, str]) -> str:
        """自定义模板变量替换"""
        for key, value in variables.items():
            template = template.replace(f"{{{{{key}}}}}", value)
            template = template.replace(f"XX", value)
        return template

    def add_script(self, intent: str, template: str):
        """添加话术模板"""
        if intent not in self.scripts:
            self.scripts[intent] = {
                "description": intent,
                "templates": [],
                "keywords": []
            }
        self.scripts[intent]["templates"].append(template)
        logger.info(f"已添加话术: {intent} -> {template[:30]}...")

    def add_keyword(self, intent: str, keyword: str):
        """添加关键词"""
        if intent in self.scripts:
            self.scripts[intent]["keywords"].append(keyword)
            logger.info(f"已添加关键词: {intent} -> {keyword}")

    def generate_contextual_reply(self, message: str, intent: str, 
                                   context: Optional[Dict] = None) -> str:
        """生成上下文感知的回复"""
        template = self.get_template(intent)
        
        if context:
            template = self.customize_template(template, context)
        
        template = self.add_human_touch(template)
        
        return template

    def get_scripts_summary(self) -> str:
        """获取话术库摘要"""
        lines = ["📚 话术库摘要\n"]
        for intent, data in self.scripts.items():
            count = len(data["templates"])
            keywords = ", ".join(data["keywords"][:3])
            if len(data["keywords"]) > 3:
                keywords += "..."
            lines.append(f"  {intent}: {count}条话术, 关键词: {keywords}")
        return "\n".join(lines)
