# -*- coding: utf-8 -*-
import time
import logging
import threading
from typing import List, Dict, Optional

from services.message_service import MessageService
from services.reply_service import ReplyService
from services.feishu_notifier import FeishuNotifier
from services.error_logger import ErrorLogger

logger = logging.getLogger(__name__)

class MessageReplyHandler:
    """
    消息回复处理器 (Refactored v6)
    核心职责：
    1. 轮询消息 (Refresh -> Scan -> Process)
    2. 两步回复 (Quick Reply -> Smart Reply)
    3. 多消息处理 (RAG -> AI Fallback)
    4. 错误处理 (CSV + Feishu)
    """

    def __init__(
        self, 
        browser_service,
        message_service: MessageService,
        reply_service: ReplyService,
        config: dict
    ):
        self.browser = browser_service
        self.msg_service = message_service
        self.reply_service = reply_service
        self.config = config
        
        # 初始化辅助服务
        self.feishu = FeishuNotifier(self.config.get('feishu', {}).get('webhook_url', ''))
        self.error_logger = ErrorLogger()
        
        # 运行状态
        self.is_running = False
        self.thread = None
        
        # 配置
        self.my_name = self.config.get('reply', {}).get('my_name', '正在码字的羊')
        self.max_scan_count = 20  # 限制扫描前20个
        
    def start(self):
        """启动消息处理线程"""
        if self.is_running:
            return
        self.is_running = True
        self.thread = threading.Thread(target=self._process_loop, daemon=True)
        self.thread.start()
        logger.info("✅ 消息回复服务已启动 (Handler v6)")

    def stop(self):
        """停止消息处理"""
        self.is_running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2)
        logger.info("🛑 消息回复服务已停止")

    def _process_loop(self):
        """主处理循环"""
        while self.is_running:
            try:
                # 1. 刷新页面 (采用刷新优先策略)
                self._refresh_page()
                
                # 2. 扫描联系人
                contact_to_process = self._scan_for_unread()
                
                # 3. 处理联系人 (如果找到)
                if contact_to_process:
                    self._process_contact(contact_to_process)
                    # 处理完一个后立即刷新，检测新状态
                    continue
                else:
                    # 无未读，等待后下一轮
                    self._smart_sleep(3, 5)
                    
            except Exception as e:
                logger.error(f"消息循环发生异常: {e}")
                self._log_error("SYSTEM", "LOOP_ERROR", str(e))
                time.sleep(5)

    def _refresh_page(self):
        """刷新消息页面"""
        try:
            page = self.browser.get_page()
            page.refresh()
            page.wait.doc_loaded(timeout=10)
            time.sleep(2) # 等待渲染
        except Exception as e:
            logger.error(f"刷新页面失败: {e}")

    def _scan_for_unread(self) -> Optional[Dict]:
        """扫描前20个联系人，返回第一个有未读的"""
        try:
            contacts = self.msg_service.get_contact_list()
            # 限制只处理前20个
            contacts = contacts[:self.max_scan_count]
            
            for contact in contacts:
                if contact.get('has_unread'):
                    logger.info(f"🔍 发现未读消息: {contact['name']}")
                    return contact
            return None
        except Exception as e:
            logger.error(f"扫描联系人失败: {e}")
            return None

    def _process_contact(self, contact: Dict):
        """处理单个联系人的消息交互。

        顺序(修复 P1)：先抓消息 → 捕获未读 → 转人工检查 → 再发快速回复 → 智能回复。
        快速回复必须在"捕获未读之后"发，否则它会污染 DOM、令未读判断失效、智能回复被跳过；
        转人工检查必须在"发任何自动回复之前"，否则命中关键词的买家也会被自动应答、绕过人工升级。
        """
        contact_name = contact.get('name', '未知')

        try:
            # 1. 点击进入聊天
            if not self.msg_service.click_contact(contact):
                self._log_error(contact_name, "CLICK_FAILED", "无法进入聊天窗口")
                return

            # 2. 先抓历史消息(在发任何回复之前，避免快速回复污染未读判断)
            all_messages = self.msg_service.get_all_chat_messages_dom(self.my_name)
            if not all_messages:
                logger.warning("未获取到历史消息，跳过")
                return
            history = [m for m in all_messages if m.get('type') in ('user', 'assistant')]

            # 3. 捕获未回复的买家消息(此刻还没发快速回复，判断干净)
            unread_msgs = self._get_unread_buyer_messages(history)
            if not unread_msgs:
                logger.info("当前没有未回复的买家消息，跳过")
                return

            # 4. 转人工检查(必须在自动回复之前)：命中 → 告警人工、停止自动回复
            #    委托 reply_service.should_transfer_to_human(默认含 投诉/退款/人工/客服)，
            #    避免 config 缺 transfer_keywords 字段时回退空列表、令转人工静默失效
            needs_human = any(
                self.reply_service.should_transfer_to_human(msg) for msg in unread_msgs
            )
            if needs_human:
                logger.info(f"⚠️ 命中转人工，停止自动回复: {contact_name}")
                try:
                    self.feishu.send_text(
                        f"🔔 转人工提醒：买家「{contact_name}」消息需人工处理。"
                        f"最新消息：{unread_msgs[-1][:50]}"
                    )
                except Exception as e:
                    logger.warning(f"转人工告警发送失败: {e}")
                return

            # 5. 发送快速回复(第一步)
            quick_reply = self.config.get('reply', {}).get('quick_reply', '您好在的哦～')
            if quick_reply:
                if not self.msg_service.send_message(quick_reply):
                    self._log_error(contact_name, "QUICK_REPLY_FAILED", "快速回复发送失败")
                    return
                logger.info(f"⚡️ 已发送快速回复: {quick_reply}")

            # 6. 智能回复(第二步)：对前面捕获的 unread 逐条 RAG→AI
            self._handle_smart_replies(unread_msgs, history, contact_name)

        except Exception as e:
            logger.error(f"处理联系人 {contact_name} 失败: {e}")
            self._log_error(contact_name, "PROCESS_ERROR", str(e))

    def _get_unread_buyer_messages(self, messages: List[Dict]) -> List[str]:
        """
        提取未回复的买家消息
        逻辑：找到列表中倒数第一个 'assistant' 消息，取其后的所有 'user' 消息
        """
        last_assistant_idx = -1
        for i in range(len(messages) - 1, -1, -1):
            if messages[i]['role'] == 'assistant':
                last_assistant_idx = i
                break
        
        unread = []
        # 如果没找到助理消息，说明全是买家消息（或者是新对话）
        start_idx = last_assistant_idx + 1
        for i in range(start_idx, len(messages)):
            msg = messages[i]
            if msg['role'] == 'user':
                unread.append(msg['content'])
        
        return unread

    def _handle_smart_replies(self, unread_msgs: List[str], full_history: List[Dict], contact_name: str):
        """处理多条消息：逐条 RAG -> AI Fallback"""
        
        # 构建当前上下文 (初始为完整历史)
        # 注意：history 里可能包含我们刚发的快速回复，也可能不包含
        # 我们把 history 作为 base context
        context = full_history.copy()
        
        for msg_content in unread_msgs:
            reply_content = None
            
            # --- A. 尝试 RAG (只用单条消息匹配) ---
            if self.reply_service.kb:
                rag_results = self.reply_service.kb.search(msg_content, n_results=1)
                if rag_results:
                    best = rag_results[0]
                    if best['distance'] < self.reply_service.similarity_threshold:
                        reply_content = best['metadata']['answer']
                        logger.info(f"✅ RAG 命中: {msg_content[:10]}... -> {reply_content[:10]}...")

            # --- B. AI Fallback (若 RAG 未命中) ---
            if not reply_content:
                # 构造符合 AI 格式的 context
                # 需要把 unread_msgs 里在当前 msg 之前的也加入 context? 
                # 是的，context 随着循环即使更新
                logger.info(f"🤖 RAG 未命中，调用 AI: {msg_content[:10]}...")
                
                # 调用 AI (不设超时，必须返回)
                # 使用 generate_reply_smart 的 AI 部分逻辑
                # 但我们需要强制 AI，而 reply_service.generate_reply_smart 会重试 RAG
                # 这里为了复用，我们直接调用 reply_service 的底层 AI 逻辑
                # 或者：构造一个专门的 prompt 包含 context
                
                # 简单起见，调用 generate_reply_smart，它内部会再查一次 RAG (无妨)，然后走 AI
                # 关键是传入累积的 context
                reply_content = self.reply_service.generate_reply_smart(msg_content, context)
            
            # --- C. 发送回复 ---
            if reply_content:
                if self.msg_service.send_message(reply_content):
                    # 更新上下文
                    context.append({'role': 'user', 'content': msg_content})
                    context.append({'role': 'assistant', 'content': reply_content})
                    logger.info(f"✅ 智能回复已发送: {reply_content[:20]}...")
                else:
                    self._log_error(contact_name, "SEND_FAILED", "智能回复发送失败")
            else:
                logger.warning(f"无法生成回复: {msg_content}")

    def _smart_sleep(self, min_s, max_s):
        """随机休眠"""
        import random
        time.sleep(random.uniform(min_s, max_s))

    def _log_error(self, contact: str, type: str, msg: str):
        """统一错误记录"""
        self.error_logger.log_error(contact, type, msg)
        self.feishu.send_error_card(contact, type, msg)
