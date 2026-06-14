#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨平台超时机制 - 使用threading.Timer替代signal（Windows兼容）"""

import threading
import logging
from typing import Callable, Any, Optional, TypeVar
from functools import wraps

logger = logging.getLogger(__name__)

T = TypeVar('T')


class TimeoutError(Exception):
    """超时异常"""
    pass


class TimeoutExecutor:
    """跨平台超时执行器"""

    def __init__(self, timeout: float = 30.0):
        self.timeout = timeout
        self._timer: Optional[threading.Timer] = None
        self._result: Any = None
        self._exception: Optional[Exception] = None
        self._completed = threading.Event()
        self._timed_out = threading.Event()

    def execute(self, func: Callable[..., T], *args, **kwargs) -> T:
        """执行函数并设置超时"""
        self._reset()
        
        def target():
            try:
                self._result = func(*args, **kwargs)
            except Exception as e:
                self._exception = e
            finally:
                self._completed.set()
                if self._timer:
                    self._timer.cancel()

        def timeout_handler():
            self._timed_out.set()
            logger.warning(f"操作超时 ({self.timeout}秒)")

        self._timer = threading.Timer(self.timeout, timeout_handler)
        self._timer.daemon = True
        self._timer.start()

        thread = threading.Thread(target=target, daemon=True)
        thread.start()

        self._completed.wait(timeout=self.timeout + 1)

        if self._timed_out.is_set():
            raise TimeoutError(f"操作超时: 超过 {self.timeout} 秒")

        if self._exception:
            raise self._exception

        return self._result

    def _reset(self):
        """重置状态"""
        if self._timer:
            self._timer.cancel()
        self._result = None
        self._exception = None
        self._completed.clear()
        self._timed_out.clear()


def with_timeout(timeout: float = 30.0):
    """超时装饰器"""
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        def wrapper(*args, **kwargs) -> T:
            executor = TimeoutExecutor(timeout)
            return executor.execute(func, *args, **kwargs)
        return wrapper
    return decorator


class RetryWithTimeout:
    """带超时的重试机制"""

    def __init__(self, timeout: float = 30.0, max_retries: int = 3, 
                 retry_delay: float = 1.0):
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_delay = retry_delay

    def execute(self, func: Callable[..., T], *args, **kwargs) -> T:
        """执行带重试的超时操作"""
        last_exception = None
        
        for attempt in range(1, self.max_retries + 1):
            try:
                executor = TimeoutExecutor(self.timeout)
                result = executor.execute(func, *args, **kwargs)
                return result
            except TimeoutError as e:
                last_exception = e
                logger.warning(f"第 {attempt}/{self.max_retries} 次尝试超时")
                if attempt < self.max_retries:
                    import time
                    time.sleep(self.retry_delay)
            except Exception as e:
                last_exception = e
                logger.warning(f"第 {attempt}/{self.max_retries} 次尝试失败: {e}")
                if attempt < self.max_retries:
                    import time
                    time.sleep(self.retry_delay)

        raise last_exception or TimeoutError("操作失败")


class AsyncTimeoutExecutor:
    """异步超时执行器（用于后台任务）"""

    def __init__(self, timeout: float = 30.0, 
                 on_complete: Optional[Callable[[Any], None]] = None,
                 on_timeout: Optional[Callable[[], None]] = None,
                 on_error: Optional[Callable[[Exception], None]] = None):
        self.timeout = timeout
        self.on_complete = on_complete
        self.on_timeout = on_timeout
        self.on_error = on_error
        self._timer: Optional[threading.Timer] = None
        self._cancelled = threading.Event()

    def execute_async(self, func: Callable[..., T], *args, **kwargs):
        """异步执行函数"""
        def target():
            try:
                if self._cancelled.is_set():
                    return
                result = func(*args, **kwargs)
                if self._timer:
                    self._timer.cancel()
                if not self._cancelled.is_set() and self.on_complete:
                    self.on_complete(result)
            except Exception as e:
                if self._timer:
                    self._timer.cancel()
                if not self._cancelled.is_set() and self.on_error:
                    self.on_error(e)

        def timeout_handler():
            self._cancelled.set()
            logger.warning(f"异步操作超时 ({self.timeout}秒)")
            if self.on_timeout:
                self.on_timeout()

        self._timer = threading.Timer(self.timeout, timeout_handler)
        self._timer.daemon = True
        self._timer.start()

        thread = threading.Thread(target=target, daemon=True)
        thread.start()

    def cancel(self):
        """取消执行"""
        self._cancelled.set()
        if self._timer:
            self._timer.cancel()


def run_with_timeout(func: Callable[..., T], timeout: float, *args, **kwargs) -> T:
    """便捷函数：执行带超时的操作"""
    executor = TimeoutExecutor(timeout)
    return executor.execute(func, *args, **kwargs)


def run_with_retry(func: Callable[..., T], timeout: float = 30.0, 
                   max_retries: int = 3, *args, **kwargs) -> T:
    """便捷函数：执行带超时和重试的操作"""
    executor = RetryWithTimeout(timeout, max_retries)
    return executor.execute(func, *args, **kwargs)
