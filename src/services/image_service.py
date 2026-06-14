# -*- coding: utf-8 -*-
"""
视觉服务 (ImageService)
使用豆包多模态能力进行图片分析（统一 API Key 认证）

依赖: requests, Pillow (可选，用于压缩图片)
"""

import os
import json
import base64
import logging
import requests
import io
from typing import Optional

logger = logging.getLogger(__name__)

# 尝试导入 Pillow 用于图片压缩
try:
    from PIL import Image
    PILLOW_AVAILABLE = True
except ImportError:
    PILLOW_AVAILABLE = False
    logger.warning("⚠️ Pillow 未安装，无法压缩图片。安装: pip install Pillow")

# 项目根目录
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class ImageService:
    """视觉服务 - 使用豆包多模态 API 进行图片理解"""

    def __init__(self, config: dict):
        """
        初始化视觉服务
        
        Args:
            config: 配置字典，复用 ai_service.providers.doubao 配置
        """
        self.config = config
        
        # 豆包 API 配置（复用现有配置）
        doubao_config = config.get('ai_service', {}).get('providers', {}).get('doubao', {})
        self.api_url = doubao_config.get('api_url', 'https://ark.cn-beijing.volces.com/api/v3/chat/completions')
        self.api_key = doubao_config.get('api_key', '')
        self.model = doubao_config.get('model', 'doubao-seed-1-8-251228')
        
        # Vision QA Prompt 路径
        self.vision_prompt_path = os.path.join(PROJECT_ROOT, 'docs', 'vision_prompt.md')
        
        if not self.api_key:
            logger.warning("⚠️ 豆包 API Key 未配置，视觉服务将不可用")

    def _compress_image(self, base64_data: str, max_size_kb: int = 300) -> str:
        """
        压缩 Base64 图片（减少 API 传输时间）
        
        Args:
            base64_data: 原始 Base64 数据
            max_size_kb: 最大文件大小（KB）
            
        Returns:
            压缩后的 Base64 数据
        """
        if not PILLOW_AVAILABLE:
            return base64_data
            
        try:
            # 解码 Base64
            if base64_data.startswith('data:image'):
                # 提取纯 Base64 部分
                base64_part = base64_data.split(',')[1] if ',' in base64_data else base64_data
            else:
                base64_part = base64_data
                
            img_data = base64.b64decode(base64_part)
            original_size = len(img_data) / 1024
            
            if original_size <= max_size_kb:
                logger.info(f"📷 图片大小 {original_size:.1f}KB，无需压缩")
                return base64_data
            
            # 打开图片
            img = Image.open(io.BytesIO(img_data))
            
            # 转换为 RGB（如果是 RGBA）
            if img.mode == 'RGBA':
                img = img.convert('RGB')
            
            # 计算压缩比例
            scale = (max_size_kb / original_size) ** 0.5
            new_width = int(img.width * scale)
            new_height = int(img.height * scale)
            
            # 调整大小
            img = img.resize((new_width, new_height), Image.LANCZOS)
            
            # 压缩为 JPEG
            buffer = io.BytesIO()
            img.save(buffer, format='JPEG', quality=85, optimize=True)
            compressed_data = buffer.getvalue()
            compressed_size = len(compressed_data) / 1024
            
            logger.info(f"📷 图片压缩: {original_size:.1f}KB -> {compressed_size:.1f}KB ({new_width}x{new_height})")
            
            return f"data:image/jpeg;base64,{base64.b64encode(compressed_data).decode()}"
            
        except Exception as e:
            logger.warning(f"⚠️ 图片压缩失败，使用原图: {e}")
            return base64_data

    def _load_vision_prompt(self) -> str:
        """加载视觉理解 Prompt 模板"""
        try:
            if os.path.exists(self.vision_prompt_path):
                with open(self.vision_prompt_path, 'r', encoding='utf-8') as f:
                    return f.read()
            else:
                logger.error(f"❌ 找不到 Prompt 文件: {self.vision_prompt_path}")
                return ""
        except Exception as e:
            logger.error(f"❌ 读取 Prompt 文件失败: {e}")
            return ""

    def _call_vision_api(self, image_content: str, prompt: str) -> Optional[str]:
        """
        调用豆包多模态 API
        
        Args:
            image_content: 图片 URL 或 Base64 数据
            prompt: 用户提示词
            
        Returns:
            LLM 返回的文本
        """
        if not self.api_key:
            logger.error("❌ API Key 未配置")
            return None
        
        try:
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}"
            }
            
            # 构建多模态消息
            # 豆包 API 支持 OpenAI 兼容格式
            if image_content.startswith('http'):
                # URL 类型，直接使用
                image_url = image_content
            else:
                # Base64 类型，先压缩
                if image_content.startswith('data:image'):
                    image_url = self._compress_image(image_content)
                else:
                    # 纯 Base64，添加前缀后压缩
                    image_url = self._compress_image(f"data:image/jpeg;base64,{image_content}")
            
            messages = [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": image_url}
                        },
                        {
                            "type": "text",
                            "text": prompt
                        }
                    ]
                }
            ]
            
            payload = {
                "model": self.model,
                "messages": messages,
                "temperature": 0.3,
                "max_tokens": 2000
            }
            
            logger.info(f"🤖 调用豆包多模态 API (模型: {self.model})...")
            response = requests.post(self.api_url, headers=headers, json=payload, timeout=120)
            
            if response.status_code == 200:
                result = response.json()
                choices = result.get('choices', [])
                if choices:
                    content = choices[0].get('message', {}).get('content', '')
                    logger.info("✅ 多模态 API 调用成功")
                    return content
            else:
                logger.error(f"❌ API 调用失败: {response.status_code} - {response.text[:200]}")
            return None
            
        except requests.exceptions.Timeout:
            logger.error("❌ API 请求超时")
            return None
        except Exception as e:
            logger.error(f"❌ API 调用异常: {e}")
            return None

    def ocr_text(self, image_url: str) -> str:
        """
        识别图片中的文字（使用多模态 LLM）
        
        Args:
            image_url: 图片 URL 或 Base64 数据
            
        Returns:
            识别出的纯文本，失败返回空字符串
        """
        prompt = "请识别并输出这张图片中的所有文字内容，保持原有格式和换行。只输出文字内容，不要添加任何解释。"
        
        result = self._call_vision_api(image_url, prompt)
        return result if result else ""

    def analyze_requirement(self, image_url: str) -> dict:
        """
        分析图片中的需求（直接多模态分析）
        
        Args:
            image_url: 图片 URL 或 Base64
            
        Returns:
            结构化需求 JSON，失败返回空字典
        """
        # 加载 Vision Prompt
        vision_prompt = self._load_vision_prompt()
        if not vision_prompt:
            return {}
        
        # 直接让多模态模型分析图片
        full_prompt = f"请仔细查看这张图片，然后按照以下要求进行分析：\n\n{vision_prompt}"
        
        logger.info("🤖 调用多模态 API 分析需求...")
        llm_response = self._call_vision_api(image_url, full_prompt)
        
        if not llm_response:
            return {}
        
        # 解析 JSON
        try:
            json_str = llm_response
            if '```json' in llm_response:
                json_str = llm_response.split('```json')[1].split('```')[0].strip()
            elif '```' in llm_response:
                json_str = llm_response.split('```')[1].split('```')[0].strip()
            
            result = json.loads(json_str)
            logger.info(f"✅ 需求分析完成: {result.get('service_category', 'Unknown')}")
            return result
        except json.JSONDecodeError as e:
            logger.error(f"❌ JSON 解析失败: {e}")
            logger.debug(f"LLM 原始返回: {llm_response[:500]}")
            return {}
