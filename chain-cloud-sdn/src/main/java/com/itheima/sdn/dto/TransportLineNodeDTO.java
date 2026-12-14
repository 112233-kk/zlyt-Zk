package com.itheima.sdn.dto;

import lombok.Data;

import java.util.ArrayList;
import java.util.List;

/**
 * 运输路线对象
 */
@Data
public class TransportLineNodeDTO {

    // 节点列表
    private List<OrganDTO> nodeList = new ArrayList<>();
    // 路线成本
    private Double cost = 0d;

}
