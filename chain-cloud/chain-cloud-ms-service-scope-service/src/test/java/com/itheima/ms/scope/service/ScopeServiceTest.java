package com.itheima.ms.scope.service;

import com.itheima.ms.scope.entity.ServiceScopeEntity;
import com.itheima.ms.scope.enums.ServiceTypeEnum;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.data.geo.Point;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.data.mongodb.core.geo.GeoJsonPoint;
import org.springframework.data.mongodb.core.geo.GeoJsonPolygon;
import org.springframework.data.mongodb.core.query.Criteria;
import org.springframework.data.mongodb.core.query.Query;

import javax.annotation.Resource;
import java.util.Arrays;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;

@SpringBootTest
public class ScopeServiceTest {

    @Resource
    private ScopeService scopeService;

    @Resource
    private MongoTemplate mongoTemplate;

    @Test
    void saveOrUpdate() {
        List<Point> pointList = Arrays.asList(new Point(116.340064,40.061245),
                new Point(116.347081,40.061836),
                new Point(116.34751,40.05842),
                new Point(116.342446,40.058092),
                new Point(116.340064,40.061245));
        Boolean result = this.scopeService.saveOrUpdate(2L, ServiceTypeEnum.ORGAN, new GeoJsonPolygon(pointList));
        System.out.println(result);
    }

    @Test
    void delete() {
    }

    @Test
    void testDelete() {
    }

    @Test
    void queryById() {
    }

    @Test
    void queryByBidAndType() {
    }

    @Test
    void queryListByPoint() {
    }

    @Test
    void testQueryListByPoint() {
        GeoJsonPoint point = new GeoJsonPoint(116.344828,40.05911);
        List<ServiceScopeEntity> serviceScopeEntities = this.scopeService.queryListByPoint(ServiceTypeEnum.ORGAN, point);
        serviceScopeEntities.forEach(serviceScopeEntity -> System.out.println(serviceScopeEntity));
    }

    @Test
    void testQueryListByPoint2() {
        String address = "北京市昌平区金燕龙办公楼";
        List<ServiceScopeEntity> serviceScopeEntities = this.scopeService.queryListByPoint(ServiceTypeEnum.ORGAN, address);
        serviceScopeEntities.forEach(serviceScopeEntity -> System.out.println(serviceScopeEntity));
    }

    @Test
    void queryAdjacentScopes() {
        // 测试查询相邻网点功能
        Double longitude = 116.344828;
        Double latitude = 40.05911;

        // 查询3个相邻网点
        List<ServiceScopeEntity> adjacentScopes = this.scopeService.queryAdjacentScopes(
            longitude, latitude, ServiceTypeEnum.ORGAN, 3);

        System.out.println("查询到的相邻网点数量: " + adjacentScopes.size());
        adjacentScopes.forEach(serviceScopeEntity -> {
            System.out.println("网点ID: " + serviceScopeEntity.getBid() +
                             ", 类型: " + serviceScopeEntity.getType());
        });
    }

    @Test
    void queryAdjacentScopesWithoutLimit() {
        // 测试查询相邻网点功能，不限制数量（使用默认值）
        Double longitude = 116.344828;
        Double latitude = 40.05911;

        List<ServiceScopeEntity> adjacentScopes = this.scopeService.queryAdjacentScopes(
            longitude, latitude, ServiceTypeEnum.ORGAN, null);

        System.out.println("查询到的相邻网点数量（无限制）: " + adjacentScopes.size());
        adjacentScopes.forEach(serviceScopeEntity -> {
            System.out.println("网点ID: " + serviceScopeEntity.getBid() +
                             ", 类型: " + serviceScopeEntity.getType());
        });
    }

    /**
     * 单元测试专用 bid，使用较大的固定值，避免和真实业务数据冲突。
     */
    private static final Long TEST_CURRENT_BID = 990001L;
    private static final Long TEST_INTERSECT_BID = 990002L;
    private static final Long TEST_NEAR_BID = 990003L;
    private static final Long TEST_FAR_BID = 990004L;
    private static final List<Long> TEST_BIDS = Arrays.asList(
            TEST_CURRENT_BID,
            TEST_INTERSECT_BID,
            TEST_NEAR_BID,
            TEST_FAR_BID
    );

    private void prepareAdjacentScopesTestData() {
        // 每次测试前先清理旧数据，避免上一次测试失败后遗留数据影响本次结果。
        cleanAdjacentScopesTestData();

        // 当前坐标所在的服务范围：测试点 116.005, 40.005 落在这个多边形内。
        this.scopeService.saveOrUpdate(TEST_CURRENT_BID, ServiceTypeEnum.ORGAN, polygon(
                new Point(116.000, 40.000),
                new Point(116.010, 40.000),
                new Point(116.010, 40.010),
                new Point(116.000, 40.010),
                new Point(116.000, 40.000)
        ));

        // 与当前服务范围存在重叠区域，用于测试 geoIntersects 查询出的“相交网点”。
        this.scopeService.saveOrUpdate(TEST_INTERSECT_BID, ServiceTypeEnum.ORGAN, polygon(
                new Point(116.008, 40.002),
                new Point(116.018, 40.002),
                new Point(116.018, 40.012),
                new Point(116.008, 40.012),
                new Point(116.008, 40.002)
        ));

        // 与当前服务范围不相交，但距离较近，用于测试 geoNear 兜底补充出的“附近网点”。
        this.scopeService.saveOrUpdate(TEST_NEAR_BID, ServiceTypeEnum.ORGAN, polygon(
                new Point(116.025, 40.000),
                new Point(116.035, 40.000),
                new Point(116.035, 40.010),
                new Point(116.025, 40.010),
                new Point(116.025, 40.000)
        ));

        // 距离较远，超过方法中 20 公里的兜底搜索范围，用于验证远距离网点不会被返回。
        this.scopeService.saveOrUpdate(TEST_FAR_BID, ServiceTypeEnum.ORGAN, polygon(
                new Point(116.500, 40.000),
                new Point(116.510, 40.000),
                new Point(116.510, 40.010),
                new Point(116.500, 40.010),
                new Point(116.500, 40.000)
        ));
    }

    private GeoJsonPolygon polygon(Point... points) {
        return new GeoJsonPolygon(Arrays.asList(points));
    }

    private void cleanAdjacentScopesTestData() {
        Query query = Query.query(Criteria.where("bid").in(TEST_BIDS)
                .and("type").is(ServiceTypeEnum.ORGAN.getCode()));
        this.mongoTemplate.remove(query, ServiceScopeEntity.class);
    }

    @Test
    void queryAdjacentScopesShouldReturnIntersectAndNearbyScopes() {
        try {
            prepareAdjacentScopesTestData();

            List<ServiceScopeEntity> adjacentScopes = this.scopeService.queryAdjacentScopes(
                    116.005, 40.005, ServiceTypeEnum.ORGAN, 3);

            Set<Long> resultBids = adjacentScopes.stream()
                    .map(ServiceScopeEntity::getBid)
                    .collect(Collectors.toSet());

            // 当前网点本身不应该出现在相邻网点结果中。
            Assertions.assertFalse(resultBids.contains(TEST_CURRENT_BID));

            // 与当前服务范围相交的网点应该优先被查询出来。
            Assertions.assertTrue(resultBids.contains(TEST_INTERSECT_BID));

            // 相交网点数量不足 limit 时，附近但不相交的网点会通过 geoNear 兜底补充进来。
            Assertions.assertTrue(resultBids.contains(TEST_NEAR_BID));

            // 远距离网点不在 20 公里范围内，不应该被返回。
            Assertions.assertFalse(resultBids.contains(TEST_FAR_BID));
        } finally {
            cleanAdjacentScopesTestData();
        }
    }

    @Test
    void queryAdjacentScopesShouldLimitResultSize() {
        try {
            prepareAdjacentScopesTestData();

            List<ServiceScopeEntity> adjacentScopes = this.scopeService.queryAdjacentScopes(
                    116.005, 40.005, ServiceTypeEnum.ORGAN, 1);
            // 限制返回数量为 1，结果集大小应严格等于 1。
            Assertions.assertEquals(1, adjacentScopes.size());
            // 返回的相邻网点不应包含当前网点自身。
            Assertions.assertNotEquals(TEST_CURRENT_BID, adjacentScopes.get(0).getBid());
        } finally {
            cleanAdjacentScopesTestData();
        }
    }
}
