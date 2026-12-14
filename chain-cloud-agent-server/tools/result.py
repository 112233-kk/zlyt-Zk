"""工具层共用的数据实体定义"""
from dataclasses import dataclass, fields
from datetime import datetime
from typing import Any, List, Optional, Type


@dataclass
class AreaInfo:
    """行政区域信息实体，对应 base-service 的 AreaDto 定义"""
    # id
    id: Optional[int] = None
    # 父级行政（市级记录的 parentId 即所属省份 ID）
    parentId: Optional[int] = None
    # 行政名称
    name: Optional[str] = None
    # 行政区域编号
    areaCode: Optional[str] = None
    # 城市编码
    cityCode: Optional[str] = None
    # 合并名称
    mergerName: Optional[str] = None
    # 简称
    shortName: Optional[str] = None
    # 邮政编码
    zipCode: Optional[str] = None
    # 行政区域等级（0: 省级 1:市级 2:区）
    level: Optional[int] = None
    # 经度
    lng: Optional[str] = None
    # 纬度
    lat: Optional[str] = None
    # 拼音
    pinyin: Optional[str] = None
    # 首字母
    first: Optional[str] = None


@dataclass
class CarriageDTO:
    """运费数据传输对象，对应 carriage-service 的 CarriageDTO 定义"""
    # 关联城市：1-全国，2-京津冀，3-江浙沪，4-川渝，5-黑吉辽
    associatedCityList: Optional[List[str]] = None
    # 计费重量，单位：kg
    computeWeight: Optional[float] = None
    # 续重价格
    continuousWeight: Optional[float] = None
    # 创建时间
    created: Optional[datetime] = None
    # 运费
    expense: Optional[float] = None
    # 首重价格
    firstWeight: Optional[float] = None
    # 运费模板id
    id: Optional[int] = None
    # 轻抛系数
    lightThrowingCoefficient: Optional[int] = None
    # 模板类型：1-同城寄，2-省内寄，3-经济区互寄，4-跨省
    templateType: Optional[int] = None
    # 运送类型：1-普快，2-特快
    transportType: Optional[int] = None
    # 更新时间
    updated: Optional[datetime] = None


@dataclass
class Coordinate:
    """坐标点数据传输对象，服务范围多边形中的一个顶点"""
    # 纬度
    latitude: Optional[float] = None
    # 经度
    longitude: Optional[float] = None


@dataclass
class ServiceScopeDTO:
    """服务范围数据传输对象，对应 service-scope 服务的 ServiceScopeDTO 定义"""
    # 业务id，可以是机构id或快递员id
    bid: Optional[int] = None
    # 类型，1-机构，2-快递员
    type: Optional[int] = None
    # 多边形坐标点，至少3个坐标点，首尾坐标必须相同
    polygon: Optional[List[Coordinate]] = None
    # 创建时间
    created: Optional[datetime] = None
    # 更新时间
    updated: Optional[datetime] = None


@dataclass
class OrganInfo:
    """机构信息实体，对应 transport 服务的机构数据定义"""
    # 机构ID
    id: Optional[str] = None
    # 机构名称
    name: Optional[str] = None
    # 机构类型
    type: Optional[int] = None
    # 联系电话
    phone: Optional[str] = None
    # 地址信息(JSON格式)
    address: Optional[str] = None
    # 纬度
    latitude: Optional[float] = None
    # 经度
    longitude: Optional[float] = None
    # 父级机构ID
    parentId: Optional[str] = None
    # 负责人姓名
    managerName: Optional[str] = None
    # 扩展信息
    extra: Optional[str] = None
    # 状态（true表示启用，false表示禁用）
    status: Optional[bool] = None


def build_dataclass(cls: Type[Any], data: Any) -> Any:
    """按 dataclass 字段过滤后构造实例

    Java 服务返回的字段可能多于本地实体定义（后续新增字段），
    直接 JsonUtil.to_obj 会因多余字段抛 TypeError，这里先过滤再构造。
    """
    if not isinstance(data, dict):
        raise ValueError(f"期望 dict，实际为 {type(data).__name__}")
    allowed = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in data.items() if k in allowed})
