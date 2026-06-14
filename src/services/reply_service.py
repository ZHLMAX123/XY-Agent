#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI回复服务 V3
支持豆包(Doubao)和DeepSeek大模型API
V3.5: 实现 "感知 -> 意图 -> 决策 -> 行动" 四步流程
"""

import os
import json
import logging
import requests
from typing import Optional, List, Dict

logger = logging.getLogger(__name__)

# 项目根目录
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.knowledge_base import KnowledgeBase
from services.image_service import ImageService

class ReplyService:
    """AI回复服务 V3 - 支持多种大模型 + 本地知识库(RAG) + 四步流程"""

    def __init__(self, config: dict):
        self.config = config
        
        # 初始化本地知识库
        try:
            self.kb = KnowledgeBase()
            # 相似度阈值 (0-1, Cosine距离, 越小越相似)
            # 0.3 约等于 85% 相似度, 0.4 约等于 80%
            self.similarity_threshold = config.get('reply', {}).get('kb_threshold', 0.35)
            logger.info(f"本地知识库已启用，相似度阈值: {self.similarity_threshold}")
        except Exception as e:
            logger.error(f"知识库加载失败: {e}")
            self.kb = None

        ai_config = config.get('ai_service', {})

        # 当前使用的提供商
        self.provider = ai_config.get('provider', 'doubao')
        self.providers = ai_config.get('providers', {})

        # 获取当前提供商配置
        provider_config = self.providers.get(self.provider, {})
        self.api_url = provider_config.get('api_url')
        self.api_key = provider_config.get('api_key')
        self.model = provider_config.get('model')

        # 回复配置
        reply_config = config.get('reply', {})
        self.system_prompt = reply_config.get(
            'system_prompt',
            '你是闲鱼卖家客服助手，回复买家咨询时要简洁、友好、专业。'
        )
        self.transfer_keywords = reply_config.get(
            'transfer_keywords',
            ['投诉', '退款', '人工', '客服']
        )
        
        # V3.5: RAG 配置阈值
        rag_config = config.get('rag', {})
        self.rag_match_threshold = rag_config.get('match_threshold', 0.85)  # 直发阈值
        self.timeout_seconds = rag_config.get('timeout_seconds', 300)  # 超时秒数
        
        # V3.5: 初始化视觉服务
        try:
            self.image_service = ImageService(config)
            logger.info("✅ 视觉服务已初始化")
        except Exception as e:
            logger.error(f"视觉服务初始化失败: {e}")
            self.image_service = None
        
        # V3.5: 加载 Prompt 模板
        self.intent_prompt = self._load_prompt('intent_prompt.md')
        self.sales_prompt = self._load_prompt('sales_prompt.md')
    
    def _load_prompt(self, filename: str) -> str:
        """加载 Prompt 模板文件"""
        try:
            prompt_path = os.path.join(PROJECT_ROOT, 'docs', filename)
            if os.path.exists(prompt_path):
                with open(prompt_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                    logger.info(f"✅ 已加载 Prompt: {filename}")
                    return content
            else:
                logger.warning(f"⚠️ Prompt 文件不存在: {prompt_path}")
                return ""
        except Exception as e:
            logger.error(f"❌ 加载 Prompt 失败: {e}")
            return ""


    def switch_provider(self, provider: str):
        """
        切换AI提供商

        Args:
            provider: 提供商名称 ('doubao' 或 'deepseek')
        """
        if provider in self.providers:
            self.provider = provider
            provider_config = self.providers[provider]
            self.api_url = provider_config.get('api_url')
            self.api_key = provider_config.get('api_key')
            self.model = provider_config.get('model')
            logger.info(f"已切换到 {provider} 提供商，模型: {self.model}")
        else:
            logger.error(f"未知的提供商: {provider}")

    # ==================== V3.5 核心方法 ====================
    
    def _is_followup_or_complaint(self, msg: str) -> tuple:
        """
        检测追问消息或负面情绪
        Returns: (is_followup, is_negative, reason)
        """
        msg_clean = msg.strip()
        
        # 追问模式 - 只检测明确的追问语义（不再判断短消息）
        followup_patterns = [
            '我上面说了', '我刚才说', '上面的问题', '刚才的',
            '你说什么', '什么意思', '没懂', '不明白',
            '你刚才', '我问的是', '回答我的问题'
        ]
        
        # 负面情绪 (应该转人工或特殊安抚)
        negative_patterns = [
            '有病', '有毛病', '智障', '傻', '脑子',
            '投诉', '举报', '退款', '差评', '骗子',
            '不买了', '算了', '再见', '拜拜',
            '牛头不对马嘴', '答非所问', '文不对题',
            '人机', '机器人', 'AI', '假的'
        ]
        
        # 检测追问 (只检测明确的追问模式，不再根据消息长度判断)
        is_followup = False
        for pattern in followup_patterns:
            if pattern in msg_clean:
                is_followup = True
                break
        
        # 检测负面情绪
        is_negative = False
        for pattern in negative_patterns:
            if pattern in msg_clean:
                is_negative = True
                break
        
        reason = ""
        if is_negative:
            reason = "检测到负面情绪"
        elif is_followup:
            reason = "检测到追问消息"
        
        return is_followup, is_negative, reason

    def generate_reply_v3(self, user_msg: str, context: dict) -> dict:
        """
        V3.5 核心方法: 生成 AI 回复 (四步流程 + 智能路由)
        """
        try:
            chat_history = context.get('chat_history', [])
            image_url = context.get('image_url')
            image_content = context.get('image_content') # Base64
            
            # ============ 0. 智能路由 (Context Routing) ============
            bypass_rag = False
            routing_reason = ""
            
            # 0.1 检测追问/负面情绪
            is_followup, is_negative, detect_reason = self._is_followup_or_complaint(user_msg)
            
            if is_negative:
                # 负面情绪 -> 直接转人工安抚
                logger.info(f"🚨 检测到负面情绪: {user_msg} -> 转人工安抚")
                return {
                    "action": "mimic_human",
                    "content": "亲亲抱歉让您不满意了🙏 我马上帮您看一下，稍等哈～",
                    "intent": "negative_emotion",
                    "reasoning": detect_reason,
                    "vision_summary": None
                }
            
            if is_followup:
                # 追问消息 -> 跳过 RAG，让 LLM 结合上下文理解
                bypass_rag = True
                routing_reason = f"智能路由: {detect_reason} -> 强制走 LLM 理解上下文"
                logger.info(f"🔄 {routing_reason}")
            
            # 0.2 检查上下文：如果上一条是图片，且当前用户消息很短，强制跳过 RAG
            if chat_history and not bypass_rag:
                last_msg = chat_history[-1]
                last_content = last_msg.get('content', '')
                last_type = last_msg.get('type', 'text')
                
                is_image_prev = (last_type == 'image') or ('[图片]' in last_content) or ('[类似图片]' in last_content)
                is_short_query = len(user_msg) < 10 # "能做吗", "多少钱"
                
                if is_image_prev and is_short_query:
                    bypass_rag = True
                    routing_reason = "上下文关联: 上一条是图片且当前提问简短 -> 强制走 LLM"
                    logger.info(f"🔄 智能路由触发: {routing_reason}")

            # ============ Step 1: 视觉处理 (Vision) ============
            processed_msg = user_msg
            vision_summary = None  # 保存图片分析结果，供调用者保存到历史
            
            # 优先使用 image_content (本地测试)，其次 image_url
            target_image = image_content if image_content else image_url
            
            if target_image and self.image_service:
                logger.info(f"🖼️ Step 1: 检测到图片，调用视觉服务...")
                try:
                    # image_service.analyze_requirement 内部通用处理 url 或 base64 (如果实现支持)
                    # 假设 analyze_requirement 接受 url 或 "data:image..."
                    # 如果 target_image 是纯 base64，添加前缀
                    image_input = target_image
                    if image_content and not image_content.startswith('http') and not image_content.startswith('data:'):
                         image_input = f"data:image/jpeg;base64,{image_content}"
                    
                    requirement = self.image_service.analyze_requirement(image_input)
                    if requirement:
                        summary = self._format_vision_summary(requirement)
                        vision_summary = summary  # 保存，供后续返回
                        processed_msg = f"[用户发送图片，需求分析] {summary}"
                        logger.info(f"✅ 视觉分析完成: {summary[:50]}...")
                except Exception as e:
                    logger.error(f"❌ 视觉处理失败: {e}")
            
            # ============ Step 2: RAG 检索 (全量传给 AI) ============
            rag_results = []  # 存储 Top K 检索结果
            
            if self.kb and not bypass_rag:
                logger.info(f"📚 Step 2: 检索话术库 (Top 15)...")
                try:
                    # 获取配置的 Top K (默认 15)
                    top_k = self.config.get('rag', {}).get('top_k', 15)
                    results = self.kb.search(processed_msg, n_results=top_k)
                    
                    if results:
                        # 格式化 Top K 结果
                        for i, res in enumerate(results):
                            sim = 1 - (res['distance'] / 2)
                            q = res['metadata'].get('question', '')
                            a = res['metadata']['answer']
                            rag_results.append({
                                "rank": i + 1,
                                "similarity": f"{sim:.1%}",
                                "question": q,
                                "answer": a
                            })
                            # 打印前5条日志供调试
                            if i < 5:
                                logger.info(f"RAG #{i+1}: 相似度={sim:.1%}, Q='{q[:20]}' A='{a[:30].replace(chr(10), ' ')}...'")
                        
                        logger.info(f"📚 [DEBUG] RAG检索结果: {len(rag_results)} 条")
                except Exception as e:
                    logger.error(f"❌ 话术库检索失败: {e}")
            
            # ============ Step 3: 意图判断 (Intent) ============
            logger.info(f"🧠 Step 3: 调用意图分类 (Bypass RAG: {bypass_rag})...")
            # 传递完整历史记录
            intent_result = self._classify_intent(processed_msg, chat_history)
            
            if intent_result:
                intent = intent_result.get('intent', '')
                required_action = intent_result.get('required_action', 'Reply')
                reasoning = intent_result.get('reasoning', '')
                
                logger.info(f"意图分类: intent={intent}, action={required_action}")
                
                if required_action == 'Transfer_Human' or intent in ['Human_Request', 'Policy_Risk']:
                    return {
                        "action": "mimic_human",
                        "content": "亲亲我在的，稍等我看下您的问题哈～",
                        "intent": intent,
                        "reasoning": reasoning or "需要人工介入",
                        "vision_summary": vision_summary
                    }
                
                if required_action == 'Wait':
                    return {
                        "action": "wait",
                        "content": "",
                        "intent": intent,
                        "reasoning": reasoning or "等待用户进一步输入",
                        "vision_summary": vision_summary
                    }
            
            # ============ Step 4: AI 回复生成 (含 RAG 参考) ============
            logger.info(f"🎯 Step 4: 调用 AI 生成回复 (历史: {len(chat_history)} 条, RAG: {len(rag_results)} 条)...")
            expert_reply = self._generate_expert_reply(processed_msg, chat_history, rag_results)
            
            if expert_reply:
                # 过滤敏感词
                safe_reply = self._replace_sensitive_words(expert_reply)
                logger.info(f"专家回复生成成功 (完整): {safe_reply}")
                return {
                    "action": "reply",
                    "content": safe_reply,
                    "intent": intent_result.get('intent', 'unknown') if intent_result else 'unknown',
                    "reasoning": "专家兜底回复" + (f" ({routing_reason})" if bypass_rag else ""),
                    "vision_summary": vision_summary
                }
            
            logger.warning("⚠️ 所有步骤都未能生成回复，降级为等待")
            return {
                "action": "wait",
                "content": "",
                "intent": "fallback",
                "reasoning": "处理失败，降级为等待",
                "vision_summary": vision_summary
            }
            
        except Exception as e:
            logger.error(f"❌ generate_reply_v3 异常: {e}")
            return {
                "action": "wait",
                "content": "",
                "intent": "error",
                "reasoning": f"处理异常: {str(e)}",
                "vision_summary": None
            }

    def _replace_sensitive_words(self, text: str) -> str:
        """敏感词/违禁词替换"""
        if not text:
            return ""
        
        replacements = {
            "微信": "v",
            "加微信": "详聊",
            "私聊": "详聊",
        }
        
        for old, new in replacements.items():
            text = text.replace(old, new)
        return text
    
    def _format_vision_summary(self, requirement: dict) -> str:
        """格式化视觉分析结果为文本摘要"""
        parts = []
        if requirement.get('service_category'):
            parts.append(f"服务类型: {requirement['service_category']}")
        if requirement.get('subject_area'):
            parts.append(f"学科领域: {requirement['subject_area']}")
        if requirement.get('specific_requirements'):
            parts.append(f"具体要求: {requirement['specific_requirements']}")
        if requirement.get('deadline'):
            parts.append(f"截止时间: {requirement['deadline']}")
        
        summary = "; ".join(parts) if parts else "需求待确认"
        logger.info(f"✅ 视觉分析完整详情: {summary}")
        return summary
    
    def _classify_intent(self, message: str, chat_history: List[Dict]) -> Optional[dict]:
        """
        调用 LLM 进行意图分类
        
        Returns:
            意图分类结果字典 (intent, sub_intent, sentiment, urgency, required_action, reasoning)
        """
        if not self.intent_prompt or not self.api_key:
            return None
        
        try:
            # 构建 Intent 分类的 system prompt
            system_content = self.intent_prompt
            
            # 构建用户输入 (包含历史记录 + 当前消息)
            # 用户要求传送所有历史记录 (Remove [-10:] limit)
            history_str = json.dumps(chat_history, ensure_ascii=False) if chat_history else "[]"
            user_content = f"""chat_history: {history_str}

current_message: {message}"""
            
            payload = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system_content},
                    {"role": "user", "content": user_content}
                ],
                "thinking": {"type": "disabled"},
                "temperature": 0.3,
                "max_tokens": 500
            }
            
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}"
            }
            
            response = requests.post(self.api_url, json=payload, headers=headers, timeout=30)
            
            if response.status_code == 200:
                result = response.json()
                content = result.get('choices', [{}])[0].get('message', {}).get('content', '')
                
                # 解析 JSON 结果
                try:
                    # 清理可能的 markdown 代码块
                    json_str = content
                    if '```json' in content:
                        json_str = content.split('```json')[1].split('```')[0].strip()
                    elif '```' in content:
                        json_str = content.split('```')[1].split('```')[0].strip()
                    
                    intent_data = json.loads(json_str)
                    logger.info(f"意图分类结果: {intent_data.get('intent')} -> {intent_data.get('required_action')}")
                    return intent_data
                except json.JSONDecodeError:
                    logger.warning(f"意图分类 JSON 解析失败: {content[:100]}")
                    return None
            else:
                logger.error(f"意图分类 API 调用失败: {response.status_code}")
                return None
                
        except Exception as e:
            logger.error(f"意图分类异常: {e}")
            return None
    
    def _generate_expert_reply(self, message: str, chat_history: List[Dict], rag_results: List[Dict] = None) -> Optional[str]:
        """
        调用 LLM + Sales Prompt 生成专家回复
        
        Args:
            message: 用户消息
            chat_history: 对话历史
            rag_results: RAG 检索结果列表 (Top 15)
        """
        if not self.api_key:
            return None
        
        try:
            # 使用 Sales Prompt 或 默认 system prompt
            system_content = self.sales_prompt if self.sales_prompt else self.system_prompt
            
            # 格式化 RAG 结果为 {Rag_Message}
            if rag_results:
                rag_message_parts = ["\n## {Rag_Message} - 话术库参考 (Top 15)\n"]
                rag_message_parts.append("以下是从话术库检索到的相关问答对，请结合用户的完整聊天历史选择最合适的回复策略：\n")
                for item in rag_results:
                    rag_message_parts.append(f"### #{item['rank']} (相似度: {item['similarity']})")
                    rag_message_parts.append(f"- 问题: {item['question']}")
                    rag_message_parts.append(f"- 回复: {item['answer']}\n")
                rag_message_parts.append("\n注意：这些是话术库的参考，你需要结合完整对话历史判断是否适用。如果用户的问题与参考不匹配，请根据上下文自行组织回复。")
                
                rag_hint = "\n".join(rag_message_parts)
                system_content = system_content + rag_hint
                logger.info(f"📝 已将 {len(rag_results)} 条 RAG 结果传给 AI")
            
            # 构建消息
            messages = [{"role": "system", "content": system_content}]
            
            # 添加历史记录 (全量)
            for msg in chat_history:
                role = msg.get('role', 'user')
                content = msg.get('content', '')
                if role in ['user', 'assistant'] and content:
                    messages.append({"role": role, "content": content})
            
            # 添加当前消息
            messages.append({"role": "user", "content": message})
            
            # 记录发送给 AI 的完整 Prompt Logs
            logger.info(f"📝 [DEBUG] 发送给AI的完整历史记录条数: {len(chat_history)} 条")
            # 打印消息列表摘要 (头尾)
            if chat_history:
                first_msg = f"{chat_history[0].get('role')}: {chat_history[0].get('content')[:20]}..."
                last_msg = f"{chat_history[-1].get('role')}: {chat_history[-1].get('content')[:20]}..."
                logger.info(f"📝 [DEBUG] 历史范围: 第一条 [{first_msg}] -> 最后一条 [{last_msg}]")
            
            payload = {
                "model": self.model,
                "messages": messages,
                "thinking": {"type": "disabled"},
                "temperature": 0.7,
                "max_tokens": 500
            }
            
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}"
            }
            
            response = requests.post(self.api_url, json=payload, headers=headers, timeout=60)
            
            if response.status_code == 200:
                result = response.json()
                reply = result.get('choices', [{}])[0].get('message', {}).get('content', '')
                if reply:
                    # 日志在 generate_reply_v3 中打印完整版
                    return reply
            else:
                logger.error(f"专家回复 API 调用失败: {response.status_code}")
            
            return None
            
        except Exception as e:
            logger.error(f"专家回复生成异常: {e}")
            return None


    def generate_reply(self, message: str, context: Optional[List[Dict]] = None) -> Optional[str]:
        """
        生成AI回复

        Args:
            message: 买家消息
            context: 历史对话上下文 [{"role": "user/assistant", "content": "..."}]

        Returns:
            AI生成的回复文本
        """
        # 0. 优先使用快速回复（确保10秒内响应）
        quick_reply = self.config.get('reply', {}).get('quick_reply')
        if quick_reply:
            logger.info(f"✅ 使用快速回复话术: {quick_reply[:30]}...")
            return quick_reply
        
        if not self.api_key:
            logger.error("API Key未配置")
            # 即使没有API Key，如果命中了知识库，也应该尝试回复
            # 但目前的逻辑结构先往下走看看
            
        # 1. 优先检索本地知识库 (RAG)
        if self.kb:
            try:
                results = self.kb.search(message, n_results=1)
                if results:
                    best_match = results[0]
                    distance = best_match['distance']
                    answer = best_match['metadata']['answer']
                    document = best_match['document']
                    
                    logger.info(f"知识库检索: '{message}' -> '{document}' (距离: {distance:.4f})")
                    
                    if distance < self.similarity_threshold:
                        logger.info(f"✅ 命中话术库! 直接回复: {answer[:30]}...")
                        return answer
                    else:
                        logger.info(f"未达到相似度阈值 ({self.similarity_threshold})，转交AI处理")
            except Exception as e:
                logger.error(f"知识库检索出错: {e}")

        # 2. 如果没命中，调用 AI
        if not self.api_key:
             return None

        try:
            messages = [{"role": "system", "content": self.system_prompt}]

            # 添加历史上下文
            if context:
                messages.extend(context)

            # 添加当前消息
            messages.append({"role": "user", "content": message})

            # 构建请求体
            payload = {
                "model": self.model,
                "messages": messages,
                "thinking": {"type": "disabled"},
                "temperature": 0.7,
                "max_tokens": 500
            }

            # 构建请求头
            headers = {
                "Content-Type": "application/json"
            }

            # 根据不同提供商设置认证头
            if self.provider == 'doubao':
                # 豆包使用 Authorization: Bearer
                headers["Authorization"] = f"Bearer {self.api_key}"
            elif self.provider == 'deepseek':
                # DeepSeek 使用 Authorization: Bearer
                headers["Authorization"] = f"Bearer {self.api_key}"

            logger.info(f"正在调用 {self.provider} API，模型: {self.model}")
            logger.debug(f"请求URL: {self.api_url}")

            response = requests.post(
                self.api_url,
                json=payload,
                headers=headers,
                timeout=60  # DeepSeek reasoner 可能需要更长时间
            )

            if response.status_code == 200:
                result = response.json()

                # 提取回复内容
                choices = result.get('choices', [])
                if choices:
                    message_obj = choices[0].get('message', {})
                    reply = message_obj.get('content', '')

                    # DeepSeek reasoner 可能有 reasoning_content
                    reasoning = message_obj.get('reasoning_content', '')
                    if reasoning:
                        logger.debug(f"推理过程: {reasoning[:200]}...")

                    logger.info(f"AI回复生成成功: {reply[:50]}...")
                    return reply
                else:
                    logger.error("API返回结果中没有choices")
                    return None
            else:
                logger.error(f"API调用失败: {response.status_code} - {response.text}")
                return None

        except requests.exceptions.Timeout:
            logger.error("API调用超时")
            return None
        except Exception as e:
            logger.error(f"生成回复时发生错误: {e}")
            return None

    def generate_reply_smart(self, message: str, context: Optional[List[Dict]] = None) -> Optional[str]:
        """
        智能回复（用于两步回复的第二步）
        跳过快速回复，只查询知识库或调用AI
        
        Args:
            message: 买家消息
            context: 历史对话上下文
            
        Returns:
            知识库答案或AI生成的回复
        """
        # 1. 优先检索本地知识库 (RAG)
        if self.kb:
            try:
                results = self.kb.search(message, n_results=1)
                if results:
                    best_match = results[0]
                    distance = best_match['distance']
                    answer = best_match['metadata']['answer']
                    document = best_match['document']
                    
                    logger.info(f"知识库检索: '{message[:30]}' -> '{document}' (距离: {distance:.4f})")
                    
                    if distance < self.similarity_threshold:
                        logger.info(f"✅ 命中话术库! 回复: {answer[:30]}...")
                        return answer
                    else:
                        logger.info(f"未达到相似度阈值 ({self.similarity_threshold})，转交AI处理")
            except Exception as e:
                logger.error(f"知识库检索出错: {e}")

        # 2. 知识库未命中，调用 AI
        if not self.api_key:
            logger.warning("API Key未配置，无法调用AI")
            return None

        try:
            messages = [{"role": "system", "content": self.system_prompt}]

            # 添加历史上下文
            if context:
                messages.extend(context)

            # 添加当前消息
            messages.append({"role": "user", "content": message})

            payload = {
                "model": self.model,
                "messages": messages,
                "thinking": {"type": "disabled"},
                "temperature": 0.7,
                "max_tokens": 500
            }

            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}"
            }

            logger.info(f"正在调用 {self.provider} API，模型: {self.model}")

            response = requests.post(
                self.api_url,
                json=payload,
                headers=headers,
                timeout=60
            )

            if response.status_code == 200:
                result = response.json()
                choices = result.get('choices', [])
                if choices:
                    reply = choices[0].get('message', {}).get('content', '')
                    logger.info(f"AI回复生成成功: {reply[:50]}...")
                    return reply
            else:
                logger.error(f"API调用失败: {response.status_code}")
                return None

        except Exception as e:
            logger.error(f"AI回复生成失败: {e}")
            return None

    def should_transfer_to_human(self, message: str) -> bool:
        """判断是否需要转人工。

        优先实时读 config（GUI 改了关键词立即生效），其次用 init 缓存，最后用默认列表——
        既避免 config 缺字段时的空列表，也避免缓存过期。
        """
        cfg = getattr(self, 'config', None) or {}
        reply_cfg = cfg.get('reply', {})
        if 'transfer_keywords' in reply_cfg:
            # 显式配置过(包括用户故意清空 [])，原样尊重
            keywords = reply_cfg['transfer_keywords'] or []
        else:
            # 未配置该字段 → 用 init 缓存，再退默认
            keywords = getattr(self, 'transfer_keywords', None) or ['投诉', '退款', '人工', '客服']
        for keyword in keywords:
            if keyword in message:
                logger.info(f"检测到转人工关键词: {keyword}")
                return True
        return False

    def set_api_key(self, api_key: str, provider: str = None):
        """设置API Key"""
        if provider and provider in self.providers:
            self.providers[provider]['api_key'] = api_key
            if provider == self.provider:
                self.api_key = api_key
        else:
            self.api_key = api_key

    def set_model(self, model: str):
        """设置模型"""
        self.model = model
        if self.provider in self.providers:
            self.providers[self.provider]['model'] = model

    def get_current_provider(self) -> str:
        """获取当前提供商"""
        return self.provider

    def get_available_providers(self) -> List[str]:
        """获取所有可用的提供商"""
        return list(self.providers.keys())
