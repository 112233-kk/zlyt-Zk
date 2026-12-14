package com.itheima.sdn.repository;

import com.itheima.sdn.entity.node.AgencyEntity;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;

import javax.annotation.Resource;

@SpringBootTest
class AgencyRepositoryTest {

    @Resource
    private AgencyRepository agencyRepository;

    @Test
    public void testFindByBid() {
        var agencyEntity = this.agencyRepository.findByBid(100280L);
        System.out.println(agencyEntity);
    }

    @Test
    public void testSave() {
        var agencyEntity = AgencyEntity.builder()
                .address("测试数据地址")
                .bid(9001L)
                .name("测试节点")
                .phone("1388888888888")
                .build();

        this.agencyRepository.save(agencyEntity);
        System.out.println(agencyEntity);
    }


    @Test
    public void testUpdate() {
        var agencyEntity = this.agencyRepository.findByBid(9001L);
        agencyEntity.setName("测试节点1");

        this.agencyRepository.save(agencyEntity);
        System.out.println(agencyEntity);
    }

    @Test
    public void testDeleteByBid() {
        var count = this.agencyRepository.deleteByBid(9001L);
        System.out.println(count);
    }

    /**
     * 查询全部
     */
    @Test
    public void testFindAll() {
        var list = this.agencyRepository.findAll();
        for (AgencyEntity agencyEntity : list) {
            System.out.println(agencyEntity);
        }
    }

    /**
     * 分页查询
     */
    @Test
    public void testPage() {
        //设置分页、排序条件，page从0开始
        var pageRequest = PageRequest.of(1, 2, Sort.by(Sort.Order.desc("bid")));
        var page = this.agencyRepository.findAll(pageRequest);
        page.getContent().forEach(System.out::println);
    }
}