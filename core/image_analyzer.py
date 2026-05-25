import os
from typing import Optional

import cv2
import numpy as np
from PIL import Image
from skimage.metrics import structural_similarity as ssim

from core.logger import app_logger as logger


class ImageAnalyzer:
    """图像分析器 — 纯逻辑，不依赖 WebDriver，可独立使用"""

    def calculate_hash(self, image: np.ndarray) -> int:
        """计算图像的感知哈希值（64位）"""
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        resized = cv2.resize(gray, (8, 8))
        avg = resized.mean()

        hash_value = 0
        for i in range(8):
            for j in range(8):
                if resized[i, j] >= avg:
                    hash_value |= 1 << (i * 8 + j)

        return hash_value

    def compare_ssim(self, img1_path: str, img2_path: str) -> float:
        """使用结构相似性指数（SSIM）比较两张图片的相似度

        :param img1_path: 第一张图片的路径
        :param img2_path: 第二张图片的路径
        :return: 相似度值，范围 0-1
        """
        img1 = cv2.imread(img1_path)
        img2 = cv2.imread(img2_path)

        if img1 is None or img2 is None:
            raise ValueError("无法读取图像文件")

        img1 = cv2.resize(img1, (300, 300))
        img2 = cv2.resize(img2, (300, 300))

        similarity_index, _ = ssim(img1, img2, full=True, multichannel=True)
        logger.info(f"SSIM相似度: {similarity_index:.4f}")
        return similarity_index

    def compare_screenshots(
        self,
        image_path1: str,
        image_path2: str,
        method: str = "ssim",
        threshold: float = 0.95,
    ) -> dict:
        """比较两张截图的相似度

        :param image_path1: 第一张截图路径
        :param image_path2: 第二张截图路径
        :param method: 比较方法 ('ssim', 'histogram', 'pixel', 'hash')
        :param threshold: 相似度阈值
        :return: 包含相似度信息的字典
        """
        if not os.path.exists(image_path1) or not os.path.exists(image_path2):
            raise FileNotFoundError("截图文件不存在")

        img1 = cv2.imread(image_path1)
        img2 = cv2.imread(image_path2)

        if img1 is None or img2 is None:
            raise ValueError("无法读取图像文件")

        if img1.shape != img2.shape:
            height = min(img1.shape[0], img2.shape[0])
            width = min(img1.shape[1], img2.shape[1])
            img1 = cv2.resize(img1, (width, height))
            img2 = cv2.resize(img2, (width, height))

        similarity = 0.0
        result = {
            "method": method,
            "similarity": similarity,
            "threshold": threshold,
            "is_similar": False,
            "details": {},
        }

        if method == "ssim":
            gray1 = cv2.cvtColor(img1, cv2.COLOR_BGR2GRAY)
            gray2 = cv2.cvtColor(img2, cv2.COLOR_BGR2GRAY)
            similarity, diff = ssim(gray1, gray2, full=True)
            result["details"]["diff_image"] = diff

        elif method == "histogram":
            hist1 = cv2.calcHist(
                [img1], [0, 1, 2], None, [256, 256, 256], [0, 256, 0, 256, 0, 256]
            )
            hist2 = cv2.calcHist(
                [img2], [0, 1, 2], None, [256, 256, 256], [0, 256, 0, 256, 0, 256]
            )
            similarity = cv2.compareHist(hist1, hist2, cv2.HISTCMP_CORREL)

        elif method == "pixel":
            diff = cv2.absdiff(img1, img2)
            total_pixels = img1.shape[0] * img1.shape[1] * img1.shape[2]
            diff_pixels = np.count_nonzero(diff)
            similarity = 1.0 - (diff_pixels / total_pixels)
            result["details"]["diff_pixels"] = diff_pixels
            result["details"]["total_pixels"] = total_pixels

        elif method == "hash":
            hash1 = self.calculate_hash(img1)
            hash2 = self.calculate_hash(img2)
            hamming_distance = bin(hash1 ^ hash2).count("1")
            similarity = 1.0 - (hamming_distance / 64.0)
            result["details"]["hash1"] = hash1
            result["details"]["hash2"] = hash2
            result["details"]["hamming_distance"] = hamming_distance

        else:
            raise ValueError(f"不支持的比较方法: {method}")

        result["similarity"] = similarity
        result["is_similar"] = similarity >= threshold

        logger.info(
            f"相似度比较结果: {similarity:.4f} ({'相似' if result['is_similar'] else '不相似'})"
        )
        return result

    def analyze_brightness(
        self, image_path: str, region: Optional[tuple] = None
    ) -> float:
        """分析图像的平均亮度

        :param image_path: 图像文件路径
        :param region: 分析区域 (x, y, width, height)，None 表示全图
        :return: 平均亮度值 (0-255)
        """
        try:
            img = Image.open(image_path)

            if region:
                x, y, width, height = region
                img = img.crop((x, y, x + width, y + height))

            gray_img = img.convert("L")
            pixels = list(gray_img.getdata())

            if not pixels:
                logger.warning("图像没有像素数据")
                return 0

            return sum(pixels) / len(pixels)

        except Exception as e:
            logger.error(f"分析图像亮度失败: {str(e)}")
            return 0

    def analyze_color_distribution(
        self, image_path: str, region: Optional[tuple] = None
    ) -> dict:
        """分析图像的颜色分布

        :param image_path: 图像文件路径
        :param region: 分析区域 (x, y, width, height)，None 表示全图
        :return: 字典包含 RGB 各通道的平均值
        """
        try:
            img = Image.open(image_path)

            if region:
                x, y, width, height = region
                img = img.crop((x, y, x + width, y + height))

            if img.mode != "RGB":
                img = img.convert("RGB")

            pixels = list(img.getdata())
            if not pixels:
                logger.warning("图像没有像素数据")
                return {"r": 0, "g": 0, "b": 0}

            total_pixels = len(pixels)
            r_sum = sum(pixel[0] for pixel in pixels)
            g_sum = sum(pixel[1] for pixel in pixels)
            b_sum = sum(pixel[2] for pixel in pixels)

            return {
                "r": r_sum / total_pixels,
                "g": g_sum / total_pixels,
                "b": b_sum / total_pixels,
            }

        except Exception as e:
            logger.error(f"分析图像颜色分布失败: {str(e)}")
            return {"r": 0, "g": 0, "b": 0}
