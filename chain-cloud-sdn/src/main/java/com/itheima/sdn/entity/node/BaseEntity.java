package com.itheima.sdn.entity.node;

import com.itheima.sdn.enums.OrganTypeEnum;
import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;
import lombok.experimental.SuperBuilder;
import org.springframework.data.geo.Point;
import org.springframework.data.neo4j.core.schema.GeneratedValue;
import org.springframework.data.neo4j.core.schema.Id;

@Data
@SuperBuilder(toBuilder = true)
@NoArgsConstructor
@AllArgsConstructor
public abstract class BaseEntity {

    @Id
    @GeneratedValue
    // Neo4j ID
    private Long id;
    // 业务id
    private Long bid;
    // 名称
    private String name;
    // 电话
    private String phone;
    // 地址
    private String address;
    // 位置坐标, x: 纬度，y: 经度
    private Point location;

    //机构类型
    public abstract OrganTypeEnum getAgencyType();

}
