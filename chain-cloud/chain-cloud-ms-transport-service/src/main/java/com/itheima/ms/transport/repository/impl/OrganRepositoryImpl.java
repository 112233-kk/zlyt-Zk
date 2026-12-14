package com.itheima.ms.transport.repository.impl;

import cn.hutool.core.bean.BeanUtil;
import cn.hutool.core.collection.CollUtil;
import cn.hutool.core.collection.ListUtil;
import cn.hutool.core.util.ObjectUtil;
import cn.hutool.core.util.StrUtil;
import com.itheima.chaincloud.domain.transport.domain.OrganDTO;
import com.itheima.ms.transport.enums.OrganTypeEnum;
import com.itheima.ms.transport.repository.OrganRepository;
import lombok.RequiredArgsConstructor;
import org.neo4j.driver.internal.InternalPoint2D;
import org.springframework.data.neo4j.core.Neo4jClient;
import org.springframework.stereotype.Component;

import java.util.List;

/**
 * 通用机构查询实现，基于 Neo4jClient 编写 Cypher 跨 label 查询
 *
 * @author zzj
 * @version 1.0
 */
@Component
@RequiredArgsConstructor
public class OrganRepositoryImpl implements OrganRepository {

    private final Neo4jClient neo4jClient;

    @Override
    public OrganDTO findByBid(Long bid) {
        var cypherQuery = StrUtil.format("""
                MATCH (n)
                WHERE n.bid = {}
                RETURN n""", bid);
        return CollUtil.getFirst(executeQuery(cypherQuery));
    }

    @Override
    public List<OrganDTO> findByBids(List<Long> bids) {
        var cypherQuery = StrUtil.format("""
                MATCH (n)
                WHERE n.bid in {}
                RETURN n""", bids);
        return executeQuery(cypherQuery);
    }

    @Override
    public List<OrganDTO> findAll(String name) {
        name = StrUtil.removeAll(name, '\'', '"');
        var cypherQuery = StrUtil.isEmpty(name) ?
                "MATCH (n) RETURN n" :
                StrUtil.format("MATCH (n) WHERE n.name CONTAINS '{}' RETURN n", name);
        return executeQuery(cypherQuery);
    }

    private List<OrganDTO> executeQuery(String cypherQuery) {
        return ListUtil.toList(this.neo4jClient.query(cypherQuery)
                .fetchAs(OrganDTO.class)
                .mappedBy((typeSystem, record) -> {
                    var map = record.get("n").asMap();
                    var organDTO = BeanUtil.toBean(map, OrganDTO.class);
                    //经纬度特殊处理，neo4j中存储的是Point类型
                    var location = (InternalPoint2D) map.get("location");
                    if (ObjectUtil.isNotEmpty(location)) {
                        organDTO.setLongitude(location.x());
                        organDTO.setLatitude(location.y());
                    }
                    //机构类型取节点的label
                    var type = CollUtil.getFirst(record.get("n").asNode().labels());
                    organDTO.setType(OrganTypeEnum.valueOf(type).getCode());
                    return organDTO;
                }).all());
    }
}
