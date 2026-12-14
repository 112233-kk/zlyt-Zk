package com.itheima.sdn.dto;

import cn.hutool.core.annotation.Alias;
import lombok.Data;

/**
 * 机构数据对象，网点、一级转运、二级转运都是看作是机构
 * BaseEntity中的location无法序列化，需要将经纬度拆开封装对象
 */
@Data
public class OrganDTO {

    // 机构id
    @Alias("bid") //业务id作为id进行封装
    private Long id;
    // 名称
    private String name;
    // 类型，1:一级转运，2：二级转运，3:网点
    private Integer type;
    // 电话
    private String phone;
    // 地址
    private String address;
    // 纬度
    private Double latitude;
    // 经度
    private Double longitude;

}
