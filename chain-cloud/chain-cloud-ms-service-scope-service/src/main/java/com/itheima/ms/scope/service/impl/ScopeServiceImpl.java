package com.itheima.ms.scope.service.impl;

import cn.hutool.core.collection.CollStreamUtil;
import cn.hutool.core.util.ObjectUtil;
import com.itheima.em.sdk.EagleMapTemplate;
import com.itheima.em.sdk.enums.ProviderEnum;
import com.itheima.ms.scope.entity.ServiceScopeEntity;
import com.itheima.ms.scope.enums.ServiceTypeEnum;
import com.itheima.ms.scope.service.ScopeService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.bson.types.ObjectId;
import org.springframework.data.geo.Distance;
import org.springframework.data.geo.Metrics;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.data.mongodb.core.geo.GeoJsonPoint;
import org.springframework.data.mongodb.core.geo.GeoJsonPolygon;
import org.springframework.data.mongodb.core.query.Criteria;
import org.springframework.data.mongodb.core.query.NearQuery;
import org.springframework.data.mongodb.core.query.Query;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;

@Slf4j
@Service
@RequiredArgsConstructor
public class ScopeServiceImpl implements ScopeService {

    private final MongoTemplate mongoTemplate;
    private final EagleMapTemplate eagleMapTemplate;

    @Override
    public Boolean saveOrUpdate(Long bid, ServiceTypeEnum type, GeoJsonPolygon polygon) {
        var query = Query.query(Criteria.where("bid").is(bid).and("type").is(type.getCode())); //构造查询条件
        var serviceScopeEntity = this.mongoTemplate.findOne(query, ServiceScopeEntity.class);
        if (null == serviceScopeEntity) {
            //新增
            serviceScopeEntity = new ServiceScopeEntity();
            serviceScopeEntity.setBid(bid);
            serviceScopeEntity.setType(type.getCode());
            serviceScopeEntity.setPolygon(polygon);
            serviceScopeEntity.setCreated(System.currentTimeMillis());
            serviceScopeEntity.setUpdated(serviceScopeEntity.getCreated());
        } else {
            //更新
            serviceScopeEntity.setPolygon(polygon);
            serviceScopeEntity.setUpdated(System.currentTimeMillis());
        }

        try {
            this.mongoTemplate.save(serviceScopeEntity);
            return true;
        } catch (Exception e) {
            log.error("新增/更新服务范围数据失败！ bid = {}, type = {}, points = {}", bid, type, polygon.getPoints(), e);
        }
        return false;
    }

    @Override
    public Boolean delete(String id) {
        var query = Query.query(Criteria.where("id").is(new ObjectId(id))); //构造查询条件
        return this.mongoTemplate.remove(query, ServiceScopeEntity.class).getDeletedCount() > 0;
    }

    @Override
    public Boolean delete(Long bid, ServiceTypeEnum type) {
        var query = Query.query(Criteria.where("bid").is(bid).and("type").is(type.getCode())); //构造查询条件
        return this.mongoTemplate.remove(query, ServiceScopeEntity.class).getDeletedCount() > 0;
    }

    @Override
    public ServiceScopeEntity queryById(String id) {
        return this.mongoTemplate.findById(new ObjectId(id), ServiceScopeEntity.class);
    }

    @Override
    public ServiceScopeEntity queryByBidAndType(Long bid, ServiceTypeEnum type) {
        var query = Query.query(Criteria.where("bid").is(bid).and("type").is(type.getCode())); //构造查询条件
        return this.mongoTemplate.findOne(query, ServiceScopeEntity.class);
    }

    @Override
    public List<ServiceScopeEntity> queryListByPoint(ServiceTypeEnum type, GeoJsonPoint point) {
        var query = Query.query(Criteria.where("polygon")
                .intersects(point)
                .and("type").is(type.getCode()));
        return this.mongoTemplate.find(query, ServiceScopeEntity.class);
    }

    @Override
    public List<ServiceScopeEntity> queryListByPoint(ServiceTypeEnum type, String address) {
        //根据详细地址查询坐标
        var geoResult = this.eagleMapTemplate.opsForBase().geoCode(ProviderEnum.AMAP, address, null);
        var coordinate = geoResult.getLocation();
        if (ObjectUtil.isEmpty(coordinate)) {
            log.warn("根据地址查询坐标失败，address：{}", address);
            return List.of();
        }
        return this.queryListByPoint(type, new GeoJsonPoint(coordinate.getLongitude(), coordinate.getLatitude()));
    }

    @Override
    public List<ServiceScopeEntity> queryAdjacentScopes(Double longitude, Double latitude, ServiceTypeEnum type, Integer limit) {
        if (ObjectUtil.hasEmpty(longitude, latitude, type)) {
            return List.of();
        }

        if (limit == null || limit <= 0) {
            // 默认限制数量为10
            limit = 10;
        }

        // 1. 将经纬度封装为 GeoJSON 点。
        // MongoDB 的 2dsphere 索引要求坐标顺序为：[经度, 纬度]，GeoJsonPoint 的构造参数也是这个顺序。
        var point = new GeoJsonPoint(longitude, latitude);

        // 2. 先查询“当前坐标点落在哪些服务范围内”。
        // 如果坐标点不属于任何服务范围，就无法判断它所在范围的相邻范围，因此直接返回空列表。
        var containingScopes = this.queryListByPoint(type, point);

        if (containingScopes.isEmpty()) {
            // 如果没有找到包含该点的服务范围，返回空列表
            return containingScopes;
        }

        // 3. 收集当前命中的服务范围 bid，后续查询相邻/附近范围时排除自身，避免把当前网点也返回给调用方。
        // 注意：一个点理论上可能落入多个重叠服务范围，因此这里不能只排除第一个范围。
        var excludeBids = CollStreamUtil.toList(containingScopes, ServiceScopeEntity::getBid);

        // 4. 优先查找与当前服务范围多边形相交的范围。
        // 这类范围通常可以理解为“边界相邻或区域有重叠”，比单纯按距离查找更贴近“相邻网点”的业务语义。
        var result = new ArrayList<ServiceScopeEntity>();
        var addedIds = new HashSet<ObjectId>();
        for (var currentScope : containingScopes) {
            if (currentScope.getPolygon() == null || result.size() >= limit) {
                continue;
            }

            // 使用 geoIntersects 查询与当前多边形相交的范围（直接相邻）。
            var query = Query.query(Criteria.where("type").is(type.getCode())
                    .and("bid").nin(excludeBids)
                    .and("polygon").intersects(currentScope.getPolygon()));
            query.limit(limit - result.size());

            var adjacentByIntersection = this.mongoTemplate.find(query, ServiceScopeEntity.class);
            for (var adjacent : adjacentByIntersection) {
                if (adjacent.getId() != null && addedIds.add(adjacent.getId())) {
                    result.add(adjacent);
                }
                if (result.size() >= limit) {
                    break;
                }
            }
        }

        // 5. 如果直接相交的范围不足 limit，再用 geoNear 按距离补足。
        // geoNear 是兜底策略：它可以找到附近但不一定与当前服务范围边界相交的服务范围。
        if (result.size() < limit) {
            var nearbyQuery = Query.query(Criteria.where("type").is(type.getCode()).and("bid").nin(excludeBids));

            var distance = new Distance(20, Metrics.KILOMETERS);
            // 由于 geoNear 返回结果中可能包含已经通过相交查询得到的数据，这里适当多查一些，给去重留出空间。
            var nearQuery = NearQuery.near(point).maxDistance(distance).query(nearbyQuery).limit(limit * 2);
            var nearbyScopes = this.mongoTemplate.geoNear(nearQuery, ServiceScopeEntity.class);

            // 合并结果并去重：同一个 Mongo 文档只保留一次，直到达到调用方要求的 limit。
            for (var content : nearbyScopes.getContent()) {
                var nearby = content.getContent();
                if (nearby.getId() != null && addedIds.add(nearby.getId())) {
                    result.add(nearby);
                }

                if (result.size() >= limit) {
                    break;
                }
            }
        }

        return result;
    }
}
