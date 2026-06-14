import logging
import os
import time
import platform
import threading
from logging.handlers import TimedRotatingFileHandler
from datetime import datetime
from pathlib import Path

class LongRunLogger:
    def __init__(self, log_dir="log/long_run"):
        self.base_log_dir = Path(log_dir)
        self.is_monitoring = False
        self._setup_monitor_thread()
        
    def setup(self):
        today_str = datetime.now().strftime("%Y-%m-%d")
        daily_log_dir = self.base_log_dir / today_str
        daily_log_dir.mkdir(parents=True, exist_ok=True)
        
        formatter = logging.Formatter(
            '%(asctime)s - [%(threadName)s] - %(name)s - %(levelname)s - %(message)s'
        )
        
        log_file = daily_log_dir / "monitor.log"
        
        handler = TimedRotatingFileHandler(
            filename=str(log_file),
            when='M',
            interval=10,
            encoding='utf-8',
            backupCount=144 
        )
        handler.suffix = "%Y-%m-%d_%H-%M.log"
        handler.setFormatter(formatter)
        handler.setLevel(logging.INFO)
        
        root_logger = logging.getLogger()
        root_logger.setLevel(logging.INFO)
        
        for h in root_logger.handlers[:]:
            if isinstance(h, logging.FileHandler):
                root_logger.removeHandler(h)
                
        root_logger.addHandler(handler)
        
        has_stream = any(isinstance(h, logging.StreamHandler) for h in root_logger.handlers)
        if not has_stream:
            console = logging.StreamHandler()
            console.setFormatter(formatter)
            root_logger.addHandler(console)
            
        logging.info(f"✅ Long-run logger started. Dir: {daily_log_dir}")
        logging.info("Config: Rotate every 10 mins, keep last 24h")

    def _setup_monitor_thread(self):
        self.start_time = time.time()
        
    def start_monitoring(self, interval=600):
        self.is_monitoring = True
        
        def _monitor_loop():
            while self.is_monitoring:
                self._log_system_snapshot()
                time.sleep(interval)
                
        t = threading.Thread(target=_monitor_loop, name="SystemMonitor", daemon=True)
        t.start()
        
    def stop_monitoring(self):
        self.is_monitoring = False

    def _log_system_snapshot(self):
        uptime = time.time() - self.start_time
        uptime_str = self._format_uptime(uptime)
        
        mem_info = "N/A"
        try:
            import psutil
            process = psutil.Process(os.getpid())
            mem = process.memory_info().rss / 1024 / 1024
            mem_info = f"{mem:.2f} MB"
        except ImportError:
            try:
                import resource
                usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                if platform.system() == 'Darwin':
                    mem = usage / 1024 / 1024 
                else:
                    mem = usage / 1024 
                mem_info = f"{mem:.2f} MB"
            except:
                pass

        snapshot = (
            f"\n{'='*40}\n"
            f"📊 System Snapshot (10min interval)\n"
            f"⏱️ Uptime: {uptime_str}\n"
            f"💾 Memory: {mem_info}\n"
            f"📅 Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"{'='*40}"
        )
        logging.info(snapshot)

    def _format_uptime(self, seconds):
        m, s = divmod(seconds, 60)
        h, m = divmod(m, 60)
        return f"{int(h)}h {int(m)}m {int(s)}s"
