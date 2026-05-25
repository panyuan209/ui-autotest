import os
import glob
from datetime import datetime
from ftplib import FTP
from typing import List, Optional, Tuple

from utils.xlog_processor import XLogProcessor
from core.logger import app_logger as logger


class FtpLogProcessor:
    """iOS端FTP日志处理器，用于从FTP服务器拉取日志并解析"""

    def __init__(
        self,
        host: str = "192.168.110.69",
        port: int = 8001,
        username: str = "Doc",
        password: str = "",
        local_log_dir: str = "ios_logs",
        remote_log_dir: str = "xLog",
    ):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.local_log_dir = local_log_dir
        self.remote_log_dir = remote_log_dir
        self.local_raw_dir = os.path.join(local_log_dir, "raw")
        self.local_decoded_dir = os.path.join(local_log_dir, "decoded")
        self.xlog_processor = XLogProcessor(local_log_dir=self.local_log_dir)
        self.latest_decoded_log = None

    def prepare_local_environment(self) -> None:
        """准备本地日志环境，创建必要的目录"""
        os.makedirs(self.local_raw_dir, exist_ok=True)
        os.makedirs(self.local_decoded_dir, exist_ok=True)

    def clean_local_logs(self, keep_last_n: int = 3) -> None:
        """清理本地日志文件，保留最新的几个


        Args:
            keep_last_n: 保留最新的N个日志文件
        """
        # 清理原始xlog文件
        xlog_files = glob.glob(os.path.join(self.local_raw_dir, "*.xlog"))
        self._clean_files(xlog_files, keep_last_n)

        # 清理解析后的log文件
        log_files = glob.glob(os.path.join(self.local_decoded_dir, "*.log"))
        self._clean_files(log_files, keep_last_n)

    def _clean_files(self, files: List[str], keep_last_n: int) -> None:
        """清理文件，只保留最新的几个

        Args:
            files: 文件列表
            keep_last_n: 保留最新的N个文件
        """
        if len(files) <= keep_last_n:
            return

        # 按修改时间排序
        sorted_files = sorted(files, key=os.path.getmtime)

        # 删除较旧的文件
        for file_path in sorted_files[:-keep_last_n]:
            try:
                os.remove(file_path)
                logger.debug(f"已删除旧日志文件: {file_path}")
            except Exception as e:
                logger.error(f"删除文件失败: {file_path}, 错误: {e}")

    def connect_ftp(self) -> Optional[FTP]:
        """连接到FTP服务器

        Returns:
            FTP对象或None（如果连接失败）
        """
        try:
            ftp = FTP()
            logger.info(f"正在连接到FTP服务器: {self.host}:{self.port}")
            ftp.connect(self.host, self.port, timeout=30)
            ftp.login(self.username, self.password)
            logger.info("已成功连接到FTP服务器 ")
            return ftp
        except Exception as e:
            logger.error(f"连接FTP服务器失败: {e}")
            return None

    def list_remote_logs(self, ftp: FTP) -> List[str]:
        """列出远程服务器上的日志文件

        获取xLog目录下的所有日志文件，不再假设有日期子目录

        Args:
            ftp: FTP连接对象

        Returns:
            日志文件名列表
        """
        logger.debug(f"切换到目录: {self.remote_log_dir}")
        ftp.cwd(self.remote_log_dir)

        file_list = []
        try:
            temp_list = []

            def dir_callback(line):
                logger.debug(f"收到目录行: {line}")
                temp_list.append(line)

            ftp.dir(dir_callback)

            for line in temp_list:
                parts = line.split()
                if len(parts) >= 9:
                    file_name = parts[-1]  # 文件名是最后一个部分
                    if file_name.endswith(".xlog") and file_name.startswith("KWLocal_"):
                        file_list.append(file_name)

        except Exception as e:
            logger.error(f"dir命令获取文件列表失败: {e}")

        logger.debug(f"找到的xlog文件列表: {file_list}")

        if not file_list:
            logger.warning("未找到任何xlog文件")
            return []

        # 按文件日期和切片编号排序（假设格式为KWLocal_YYYYMMDD-N.xlog或KWLocal_YYYYMMDD.xlog）
        def get_sort_key(filename):
            # 提取日期部分
            date_part = filename.split("KWLocal_")[1].split(".xlog")[0]
            date_only = date_part.split("-")[0] if "-" in date_part else date_part

            # 提取切片编号，如果有
            slice_num = 0
            if "-" in date_part:
                try:
                    slice_num = int(date_part.split("-")[1])
                except (ValueError, IndexError):
                    pass

            return (date_only, slice_num)

        file_list.sort(key=get_sort_key, reverse=True)

        logger.info(f"排序后的xlog文件列表: {file_list}")
        return file_list

    def get_latest_logs(self, max_files: int = 1) -> List[Tuple[str, datetime]]:
        """获取最新的日志文件

        Args:
            max_files: 最多获取的文件数量

        Returns:
            成功下载的文件路径列表及对应的文件日期
        """
        downloaded_files = []

        try:
            # 准备本地环境
            self.prepare_local_environment()

            # 连接FTP
            ftp = self.connect_ftp()
            if not ftp:
                return downloaded_files

            # 获取远程文件列表（已包含日期目录路径）
            remote_files = self.list_remote_logs(ftp)
            if not remote_files:
                logger.warning("远程服务器上没有找到符合条件的日志文件")
                ftp.quit()
                return downloaded_files

            # 下载最新的文件，限制数量
            files_to_download = remote_files[:max_files]
            logger.info(f"准备下载的文件: {files_to_download}")

            for remote_file in files_to_download:
                try:
                    # 直接从文件名解析日期
                    date_str = remote_file.split("KWLocal_")[1].split(".xlog")[0]
                    if "-" in date_str:
                        date_str = date_str.split("-")[0]  # 移除切片编号部分

                    try:
                        # 尝试解析YYYYMMDD格式的日期
                        file_date = datetime.strptime(date_str, "%Y%m%d")
                    except ValueError:
                        logger.warning(
                            f"无法从文件名 {remote_file} 解析日期，使用当前日期"
                        )
                        file_date = datetime.now()

                    # 构建本地保存路径
                    local_file_path = os.path.join(self.local_raw_dir, remote_file)

                    # 下载文件
                    logger.info(f"正在下载文件: {remote_file} -> {local_file_path}")
                    with open(local_file_path, "wb") as local_file:
                        ftp.retrbinary(f"RETR {remote_file}", local_file.write)

                    downloaded_files.append((local_file_path, file_date))
                    logger.info(f"成功下载文件: {remote_file}")
                except Exception as e:
                    logger.error(f"下载文件 {remote_file} 失败: {e}")

            ftp.quit()
            return downloaded_files
        except Exception as e:
            logger.error(f"获取最新日志失败: {e}")
            return downloaded_files

    def decode_log_file(self, file_path: str) -> Optional[str]:
        """解析下载的日志文件

        Args:
            file_path: 本地日志文件路径

        Returns:
            解析后的日志文件路径或None
        """
        try:
            # 使用XLogProcessor中的解析方法
            decoded_path = self.xlog_processor.decode_xlog_file(file_path)

            if decoded_path:
                # 将解析后的文件移动到decoded目录
                filename = os.path.basename(decoded_path)
                new_path = os.path.join(self.local_decoded_dir, filename)

                # 如果目标文件已存在，先删除
                if os.path.exists(new_path):
                    os.remove(new_path)

                # 移动文件
                import shutil

                shutil.move(decoded_path, new_path)

                logger.info(f"日志解析成功: {new_path}")
                return new_path
            else:
                logger.error(f"日志解析失败: {file_path}")
                return None

        except Exception as e:
            logger.error(f"解析日志时出错: {e}")
            return None

    def fetch_and_decode_latest_log(self) -> Optional[str]:
        """拉取并解析最新的日志文件

        Returns:
            解析后的日志文件路径或None
        """
        # 清理本地日志
        self.clean_local_logs()

        # 获取最新的日志文件
        downloaded_files = self.get_latest_logs(max_files=1)

        if not downloaded_files:
            logger.warning("没有找到新的日志文件")
            return None

        # 解析最新的日志文件
        local_path, _ = downloaded_files[0]
        decoded_path = self.decode_log_file(local_path)

        if decoded_path:
            self.latest_decoded_log = decoded_path

        return decoded_path

    def get_decoded_log_path(self) -> Optional[str]:
        """获取最新解析后的日志文件路径

        Returns:
            解析后的日志文件路径或None
        """
        return self.latest_decoded_log
