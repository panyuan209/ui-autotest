import glob
import os
import subprocess
import time
import traceback
from typing import Optional

from utils import decode_mars_crypt_log_file
from core.enums import ProjectPath
from core.logger import app_logger as logger


class XLogProcessor:
    """XLog日志处理器"""

    def __init__(self, local_log_dir=ProjectPath.XLOG_PATH):
        # 如果是枚举类型，获取其value属性；否则直接使用字符串值
        if hasattr(local_log_dir, 'value'):
            self.local_log_dir = local_log_dir.value
        else:
            self.local_log_dir = local_log_dir
        self.app_log_dir = os.path.join(self.local_log_dir, "app")
        self.decoded_log_path: Optional[str] = None

    def prepare_log_environment(self) -> bool:
        """准备日志环境"""
        try:
            os.makedirs(self.app_log_dir, exist_ok=True)
            self._clean_log_files()
            return self._pull_device_logs()
        except Exception as e:
            logger.error(f"准备日志环境失败: {e}")
            return False

    def _clean_log_files(self) -> None:
        """清理日志文件"""
        patterns = ["*.xlog", "*.log"]
        for pattern in patterns:
            for file in glob.glob(os.path.join(self.app_log_dir, pattern)):
                try:
                    os.remove(file)
                except Exception:
                    pass

    def _pull_device_logs(self) -> bool:
        """从设备拉取日志"""
        device_log_dir = "/storage/emulated/0/Download/KuwoMusic/xlog/app"
        pull_cmd = f"adb pull {device_log_dir} {self.local_log_dir}"
        result = subprocess.run(pull_cmd, shell=True, capture_output=True, text=True)
        return result.returncode == 0

    def decode_latest_xlog(
        self, max_retries: int = 2, retry_delay: float = 1.5
    ) -> Optional[str]:
        """解析最新的xlog文件"""
        for attempt in range(max_retries):
            try:
                time.sleep(retry_delay * (attempt + 1))

                xlog_files = glob.glob(os.path.join(self.app_log_dir, "*.xlog"))
                if not xlog_files:
                    continue

                latest_xlog = max(xlog_files, key=os.path.getmtime)
                decoded_log = self.decode_xlog_file(latest_xlog)

                if decoded_log:
                    self.decoded_log_path = decoded_log
                    return decoded_log

            except Exception as e:
                logger.error(f"解析日志失败 (尝试 {attempt + 1}): {e}")

        return None

    def get_decoded_log_path(self) -> Optional[str]:
        """获取解析后的日志文件路径"""
        return self.decoded_log_path

    def decode_xlog_file(self, xlog_file_path: str) -> str:
        """解密 xlog 文件并返回解密后的日志文件路径"""
        try:
            # 解密后的日志文件路径
            decoded_log_path = xlog_file_path + ".log"

            # 确保之前的日志文件被删除
            if os.path.exists(decoded_log_path):
                os.remove(decoded_log_path)

            # 调用解密函数
            decode_mars_crypt_log_file.ParseFile(xlog_file_path, decoded_log_path)

            # 验证文件是否成功创建
            if os.path.exists(decoded_log_path):
                return decoded_log_path
            else:
                print(f"解密后的文件未生成: {decoded_log_path}")
                return None

        except Exception as e:
            print(f"解密日志文件时出错: {e}")
            print(f"错误详情: {traceback.format_exc()}")
            return None

    def cleanup(self) -> None:
        """清理解析后的日志文件"""
        if self.decoded_log_path and os.path.exists(self.decoded_log_path):
            try:
                # 创建归档目录
                archive_dir = os.path.join(self.local_log_dir, "archived_logs")
                os.makedirs(archive_dir, exist_ok=True)

                # 获取当前日期作为文件名
                today = time.strftime("%Y-%m-%d")
                log_filename = os.path.basename(self.decoded_log_path)
                base_name, ext = os.path.splitext(log_filename)
                archive_file = os.path.join(archive_dir, f"{today}{ext}")

                # 移动文件到归档目录（如果当天已有日志，则会覆盖）
                import shutil

                shutil.copy2(self.decoded_log_path, archive_file)
                logger.info(f"日志文件已归档: {archive_file}")

                # 删除原始解析文件
                os.remove(self.decoded_log_path)
            except Exception as e:
                logger.error(f"归档日志文件失败: {e}")
