import requests


class ApiClient:
    def get(self, base_url, endpoint, params=None):
        """
        发送GET请求
        :param base_url: API基础地址
        :param endpoint: API端点
        :param params: 请求参数
        :return: 响应数据
        """
        url = f"{base_url}{endpoint}"
        try:
            response = requests.get(url, params=params)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            raise Exception(f"API请求失败: {str(e)}")

    def post(self, base_url, endpoint, data=None):
        """
        发送POST请求
        :param base_url: API基础地址
        :param endpoint: API端点
        :param data: 请求体数据
        :return: 响应数据
        """
        url = f"{base_url}{endpoint}"
        try:
            response = requests.post(url, json=data)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            raise Exception(f"API请求失败: {str(e)}")
