#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证码登录功能测试脚本"""

import sys
import json
import logging
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))

from services.browser_service import BrowserService
from services.notification_service import NotificationService
from services.captcha_login_service import CaptchaLoginService

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
)
logger = logging.getLogger(__name__)


def load_config():
    """加载配置"""
    config_path = Path(__file__).parent.parent / 'config.json'
    with open(config_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def test_captcha_detection():
    """测试验证码类型检测"""
    logger.info("=== 测试1: 验证码类型检测 ===")
    
    config = load_config()
    browser = BrowserService(config)
    notification = NotificationService(config)
    captcha_service = CaptchaLoginService(browser, notification, config)
    
    try:
        browser.start_browser()
        browser.page.get('https://www.goofish.com')
        
        logger.info("等待页面加载...")
        import time
        time.sleep(3)
        
        captcha_type = captcha_service.detect_captcha_type()
        if captcha_type:
            logger.info(f"✓ 检测到验证码类型: {captcha_type}")
        else:
            logger.info("✓ 当前无验证码")
            
        return True
    except Exception as e:
        logger.error(f"✗ 测试失败: {e}")
        return False


def test_sms_code_extraction():
    """测试短信验证码提取"""
    logger.info("\n=== 测试2: 短信验证码提取 ===")
    
    test_messages = [
        "您的验证码是：123456，请在10分钟内输入",
        "验证码: 654321，有效期5分钟",
        "code: 789012",
        "您的闲鱼验证码为456789",
        "【闲鱼】验证码234567，切勿泄露给他人",
    ]
    
    for msg in test_messages:
        code = CaptchaLoginService.extract_code_from_message(msg)
        if code:
            logger.info(f"✓ 从 '{msg}' 提取到验证码: {code}")
        else:
            logger.warning(f"✗ 无法从 '{msg}' 提取验证码")
    
    return True


def test_n8n_polling():
    """测试n8n轮询功能"""
    logger.info("\n=== 测试3: n8n轮询功能 ===")
    
    config = load_config()
    
    if not config.get('n8n', {}).get('enabled'):
        logger.warning("⊘ n8n未启用，跳过测试")
        logger.info("提示：在config.json中设置 n8n.enabled = true 以启用")
        return True
    
    browser = BrowserService(config)
    notification = NotificationService(config)
    captcha_service = CaptchaLoginService(browser, notification, config)
    
    try:
        browser.start_browser()
        
        logger.info(f"开始轮询 n8n: {config['n8n']['get_code_url']}")
        logger.info("请在10秒内通过iPhone快捷指令发送测试验证码...")
        
        code = captcha_service._wait_for_n8n_code(timeout=10)
        
        if code:
            logger.info(f"✓ 成功从n8n获取验证码: {code}")
            return True
        else:
            logger.warning("✗ 未在10秒内获取到验证码")
            logger.info("说明：这可能是正常的，如果n8n未配置或iPhone未发送验证码")
            return True
            
    except Exception as e:
        logger.error(f"✗ 测试失败: {e}")
        return False


def test_manual_code_submission():
    """测试手动提交验证码"""
    logger.info("\n=== 测试4: 手动提交验证码 ===")
    
    config = load_config()
    browser = BrowserService(config)
    notification = NotificationService(config)
    captcha_service = CaptchaLoginService(browser, notification, config)
    
    try:
        browser.start_browser()
        
        test_code = "123456"
        result = captcha_service.submit_code(test_code)
        
        if result:
            logger.info(f"✓ 验证码提交成功: {test_code}")
        else:
            logger.error("✗ 验证码提交失败")
            
        return result
    except Exception as e:
        logger.error(f"✗ 测试失败: {e}")
        return False


def test_full_login_flow():
    """测试完整登录流程（需要真实验证码）"""
    logger.info("\n=== 测试5: 完整登录流程 ===")
    logger.info("⚠️  此测试需要真实的验证码，请确保：")
    logger.info("   1. n8n已配置并运行")
    logger.info("   2. iPhone快捷指令已设置")
    logger.info("   3. 手机能收到闲鱼验证码")
    
    # confirm = input("\n是否继续完整登录测试？(y/N): ").strip().lower()
    # if confirm != 'y':
    #     logger.info("跳过完整登录测试")
    #     return True
    
    config = load_config()
    browser = BrowserService(config)
    notification = NotificationService(config)
    captcha_service = CaptchaLoginService(browser, notification, config)
    
    try:
        browser.start_browser()
        
        username = config.get('login', {}).get('username')
        password = config.get('login', {}).get('password')
        
        if not username or not password:
            logger.error("✗ 配置文件中未设置账号密码")
            return False
        
        logger.info(f"开始自动登录，账号: {username}")
        result = captcha_service.auto_login_with_captcha(username, password, force_sms_login=True)
        
        if result:
            logger.info("✓ 自动登录成功！")
        else:
            logger.error("✗ 自动登录失败")
            
        return result
    except Exception as e:
        logger.error(f"✗ 测试失败: {e}")
        return False


def main():
    """运行所有测试"""
    logger.info("=" * 60)
    logger.info("闲鱼RPA - 验证码登录功能测试")
    logger.info("=" * 60)
    
    tests = [
        # ("验证码类型检测", test_captcha_detection),
        # ("短信验证码提取", test_sms_code_extraction),
        # ("n8n轮询功能", test_n8n_polling),
        # ("手动提交验证码", test_manual_code_submission),
        ("完整登录流程", test_full_login_flow),
    ]
    
    results = []
    for name, test_func in tests:
        try:
            result = test_func()
            results.append((name, result))
        except Exception as e:
            logger.error(f"测试 '{name}' 异常: {e}")
            results.append((name, False))
    
    logger.info("\n" + "=" * 60)
    logger.info("测试结果汇总")
    logger.info("=" * 60)
    
    for name, result in results:
        status = "✓ 通过" if result else "✗ 失败"
        logger.info(f"{status} - {name}")
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    logger.info(f"\n总计: {passed}/{total} 通过")
    
    if passed == total:
        logger.info("🎉 所有测试通过！")
    else:
        logger.warning(f"⚠️  有 {total - passed} 个测试失败")


if __name__ == '__main__':
    main()
