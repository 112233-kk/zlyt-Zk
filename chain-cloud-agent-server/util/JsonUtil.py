import orjson
from dataclasses import is_dataclass, asdict, dataclass
from datetime import datetime, date
from decimal import Decimal
from typing import Any, Type, TypeVar

T = TypeVar("T")


class JsonUtil:

    @staticmethod
    def to_str(data: Any) -> str:
        """
        将 Python 对象序列化为 JSON 字符串。
        支持 dataclass、datetime、date、Decimal。
        """

        def default(obj):
            if is_dataclass(obj):
                return asdict(obj)  # 将 dataclass 转为 dict
            if isinstance(obj, (datetime, date)):
                return obj.isoformat()  # datetime/date 转 ISO 格式字符串
            if isinstance(obj, Decimal):
                return float(obj)  # Decimal 转 float
            raise TypeError(f"对象类型 {type(obj)} 不可序列化")

        return orjson.dumps(data, default=default).decode("utf-8")

    @staticmethod
    def to_obj(json_str: str, cls: Type[T] = None) -> Any:
        """
        将 JSON 字符串反序列化为 Python 对象。
        支持从非标准字符串中提取 JSON 内容进行反序列化。
        如果 cls 是 dataclass 或 BaseModel，则返回对应实例。
        否则返回 dict/list 等原生类型。

        Args:
            json_str: JSON 字符串或包含 JSON 的字符串
            cls: 目标类型，支持 dataclass 或 Pydantic BaseModel

        Returns:
            反序列化后的 Python 对象

        Examples:
            # 标准 JSON 字符串
            JsonUtil.to_obj('{"name": "test", "value": 123}')

            # 包含 JSON 的非标准字符串
            text = "响应内容：{\"name\": \"test\", \"value\": 123}，处理完成"
            JsonUtil.to_obj(text)
        """
        if json_str is None:
            return None

        # 如果已经是 dict/list，直接使用
        if isinstance(json_str, (dict, list)):
            obj = json_str
        else:
            # 尝试从字符串中提取 JSON 内容
            # 兼容方案
            extracted_json = JsonUtil._extract_json_from_text(json_str)
            obj = orjson.loads(extracted_json)

        if cls is None:
            return obj

        # 检查是否为 dataclass
        if is_dataclass(cls):
            return cls(**obj)

        # 检查是否为 BaseModel (Pydantic模型)
        try:
            # 尝试导入 BaseModel
            from pydantic import BaseModel
            if isinstance(cls, type) and issubclass(cls, BaseModel):
                # 支持 Pydantic v2 (推荐方法)
                if hasattr(cls, 'model_validate'):
                    return cls.model_validate(obj)
                # 兼容 Pydantic v1
                elif hasattr(cls, 'parse_obj'):
                    return cls.parse_obj(obj)
                # 降级到构造函数方式
                else:
                    return cls(**obj)
        except ImportError:
            # 如果项目中没有安装 pydantic，则跳过 BaseModel 支持
            pass
        except Exception:
            # 如果 BaseModel 转换失败，尝试其他方法或返回原始对象
            pass

        return obj

    @staticmethod
    def _extract_json_from_text(text: str) -> str:
        """
        从文本中提取 JSON 字符串。
        支持多种 JSON 格式：
        - 标准 JSON：{"key": "value"}
        - 数组 JSON：[{"key": "value"}]
        - 嵌套在其他文本中的 JSON

        Args:
            text: 包含 JSON 的文本

        Returns:
            提取出的标准 JSON 字符串

        Raises:
            ValueError: 当无法提取有效 JSON 时抛出
        """
        if not isinstance(text, str):
            raise ValueError(f"输入必须是字符串类型，当前类型：{type(text)}")

        text = text.strip()

        # 如果已经是标准 JSON 格式，直接返回
        if (text.startswith('{') and text.endswith('}')) or (text.startswith('[') and text.endswith(']')):
            try:
                orjson.loads(text)
                return text
            except:
                pass  # 继续尝试提取

        # 尝试查找 JSON 对象 {...}
        json_objects = []
        stack = []
        start_idx = -1

        for i, char in enumerate(text):
            if char == '{':
                if not stack:
                    start_idx = i
                stack.append(char)
            elif char == '}':
                if stack:
                    stack.pop()
                    if not stack and start_idx != -1:
                        # 找到一个完整的 JSON 对象
                        json_candidate = text[start_idx:i+1]
                        try:
                            orjson.loads(json_candidate)
                            json_objects.append(json_candidate)
                        except:
                            pass
                        start_idx = -1

        # 尝试查找 JSON 数组 [...]
        json_arrays = []
        stack = []
        start_idx = -1

        for i, char in enumerate(text):
            if char == '[':
                if not stack:
                    start_idx = i
                stack.append(char)
            elif char == ']':
                if stack:
                    stack.pop()
                    if not stack and start_idx != -1:
                        # 找到一个完整的 JSON 数组
                        json_candidate = text[start_idx:i+1]
                        try:
                            orjson.loads(json_candidate)
                            json_arrays.append(json_candidate)
                        except:
                            pass
                        start_idx = -1

        # 优先返回 JSON 对象，然后是数组
        if json_objects:
            return json_objects[0]  # 返回第一个有效的 JSON 对象
        elif json_arrays:
            return json_arrays[0]  # 返回第一个有效的 JSON 数组

        # 如果都没有找到，尝试正则表达式匹配常见模式
        import re

        # 匹配 {...} 模式
        pattern_obj = r'\{[^}]*\}'
        matches = re.findall(pattern_obj, text)
        for match in matches:
            try:
                orjson.loads(match)
                return match
            except:
                continue

        # 匹配 [...] 模式
        pattern_arr = r'\[[^\]]*\]'
        matches = re.findall(pattern_arr, text)
        for match in matches:
            try:
                orjson.loads(match)
                return match
            except:
                continue

        # 如果所有方法都失败，抛出异常
        raise ValueError(f"无法从文本中提取有效的 JSON 内容：{text[:100]}{'...' if len(text) > 100 else ''}")
