from core.data_factory import DataFactory


class User(DataFactory):
    """Demo 用户数据工厂"""

    def get_default_user(self) -> dict:
        """获取默认测试用户"""
        return {"username": "demo_user", "password": "demo_password"}

    def generate_user(self, **kwargs):
        """
        生成随机用户数据

        Args:
            **kwargs: 可覆盖的用户属性

        Returns:
            dict: 用户数据
        """
        data = {
            "username": self.faker.user_name(),
            "password": self.faker.password(),
            "email": self.faker.email(),
            "phone": self.faker.phone_number(),
        }
        data.update(kwargs)
        return data
