"""
forbidden_words.py — 闲鱼商品上架违禁词检测模块

提供 ForbiddenWordChecker 类，支持：
- 纯文本违禁词检测与替换
- 基于豆包视觉 API 的图片 OCR 违禁词检测
"""

import base64
import logging
from pathlib import Path
from typing import Any

import requests

logger = logging.getLogger(__name__)


class ForbiddenWordChecker:
    """违禁词检测器"""

    # 闲鱼通用违禁词列表(虚假宣传 / 外站引流 / 平台违规)
    FORBIDDEN_WORDS = [
        # 虚假宣传
        "最低价", "全网最低", "第一", "最好", "100%", "假一赔十",
        # 平台违规 / 外站引流
        "加微信", "加QQ", "私聊", "走咸鱼", "线下交易", "微信", "QQ",
        # 其他
        "发票", "刷单", "好评返现",
    ]

    # 替换映射 (违禁词 → 安全词)
    REPLACEMENT_MAP = {
        "加微信": "详聊",
        "加QQ": "详聊",
        "微信": "v",
        "私聊": "详聊",
        "全网最低": "优惠价",
        "最低价": "优惠价",
    }

    # 豆包视觉 API OCR 提示词
    _OCR_PROMPT = (
        "请识别图片中所有可见文字，完整输出，不要遗漏任何文字内容。"
        "只输出识别到的文字，不要添加任何解释或格式。"
    )

    # ------------------------------------------------------------------ #
    # 公开方法                                                              #
    # ------------------------------------------------------------------ #

    def check_text(self, text: str) -> dict[str, Any]:
        """检测文案中的违禁词。

        Args:
            text: 待检测的文本字符串。

        Returns:
            {
                "has_forbidden": bool,
                "found_words": list[str],
                "cleaned_text": str,
            }
        """
        if not text:
            logger.debug("check_text: 收到空文本，跳过检测")
            return {"has_forbidden": False, "found_words": [], "cleaned_text": text}

        text_lower = text.lower()
        found_words = [
            word for word in self.FORBIDDEN_WORDS
            if word.lower() in text_lower
        ]

        has_forbidden = bool(found_words)
        if has_forbidden:
            logger.info("check_text: 检测到违禁词 %s", found_words)

        return {
            "has_forbidden": has_forbidden,
            "found_words": found_words,
            "cleaned_text": self.clean_text(text),
        }

    def clean_text(self, text: str) -> str:
        """替换文案中的违禁词为安全词。

        仅替换 REPLACEMENT_MAP 中有映射的词；其余违禁词保留原样（调用方
        可进一步决定是否屏蔽整个字段）。

        Args:
            text: 原始文本字符串。

        Returns:
            替换后的文本字符串。
        """
        if not text:
            return text

        result = text
        for forbidden, safe in self.REPLACEMENT_MAP.items():
            if forbidden in result:
                result = result.replace(forbidden, safe)
                logger.debug("clean_text: 替换 '%s' → '%s'", forbidden, safe)

        return result

    def check_image_ocr(self, image_path: str, api_config: dict[str, str]) -> dict[str, Any]:
        """用豆包视觉模型检测图片中的违禁词。

        Args:
            image_path: 本地图片路径（支持 JPG / PNG / WEBP 等常见格式）。
            api_config: API 配置字典，需包含以下键：
                - "api_url" (str): 豆包视觉 API 端点，例如
                    "https://ark.cn-beijing.volces.com/api/v3/chat/completions"
                - "api_key" (str): 访问密钥。
                - "model"   (str): 模型名称，例如
                    "doubao-seed-2-0-mini-260215"

        Returns:
            {
                "has_forbidden": bool,
                "found_words": list[str],
                "ocr_text": str,
            }

        Raises:
            FileNotFoundError: 图片文件不存在。
            KeyError: api_config 缺少必要键。
            requests.HTTPError: API 返回非 2xx 状态码。
        """
        # 1. 校验必要配置键
        required_keys = ("api_url", "api_key", "model")
        missing = [k for k in required_keys if k not in api_config]
        if missing:
            raise KeyError(f"check_image_ocr: api_config 缺少必要键: {missing}")

        # 2. 读取图片并转 base64
        path = Path(image_path)
        if not path.exists():
            raise FileNotFoundError(f"check_image_ocr: 图片文件不存在: {image_path}")

        suffix = path.suffix.lower().lstrip(".")
        mime_type = _SUFFIX_TO_MIME.get(suffix, "image/jpeg")

        with path.open("rb") as f:
            image_b64 = base64.b64encode(f.read()).decode("utf-8")

        logger.debug(
            "check_image_ocr: 已读取图片 %s (mime=%s, b64_len=%d)",
            image_path, mime_type, len(image_b64),
        )

        # 3. 调用豆包视觉 API
        ocr_text = self._call_doubao_vision(
            api_url=api_config["api_url"],
            api_key=api_config["api_key"],
            model=api_config["model"],
            image_b64=image_b64,
            mime_type=mime_type,
        )

        # 4. 对 OCR 文本调用 check_text
        result = self.check_text(ocr_text)
        return {
            "has_forbidden": result["has_forbidden"],
            "found_words": result["found_words"],
            "ocr_text": ocr_text,
        }

    # ------------------------------------------------------------------ #
    # 私有辅助方法                                                          #
    # ------------------------------------------------------------------ #

    def _call_doubao_vision(
        self,
        api_url: str,
        api_key: str,
        model: str,
        image_b64: str,
        mime_type: str,
    ) -> str:
        """向豆包视觉 API 发送请求并返回识别文本。

        Args:
            api_url:    API 端点 URL。
            api_key:    Bearer 令牌。
            model:      模型标识符。
            image_b64:  Base64 编码的图片数据。
            mime_type:  图片 MIME 类型。

        Returns:
            模型输出的文本内容。

        Raises:
            requests.HTTPError: API 返回非 2xx 状态码。
        """
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{mime_type};base64,{image_b64}",
                            },
                        },
                        {
                            "type": "text",
                            "text": self._OCR_PROMPT,
                        },
                    ],
                }
            ],
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        logger.info("check_image_ocr: 调用豆包视觉 API, model=%s", model)
        response = requests.post(api_url, json=payload, headers=headers, timeout=30)
        response.raise_for_status()

        data = response.json()
        ocr_text: str = data["choices"][0]["message"]["content"]
        logger.debug("check_image_ocr: OCR 结果 (前200字): %s", ocr_text[:200])
        return ocr_text


# ------------------------------------------------------------------ #
# 模块级常量                                                            #
# ------------------------------------------------------------------ #

_SUFFIX_TO_MIME: dict[str, str] = {
    "jpg":  "image/jpeg",
    "jpeg": "image/jpeg",
    "png":  "image/png",
    "webp": "image/webp",
    "gif":  "image/gif",
    "bmp":  "image/bmp",
}
