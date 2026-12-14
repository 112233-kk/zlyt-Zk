package com.itheima.ms.transport.service.impl;

import cn.hutool.core.bean.BeanUtil;
import cn.hutool.core.collection.CollUtil;
import cn.hutool.core.lang.tree.TreeUtil;
import cn.hutool.core.util.ObjectUtil;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.itheima.chaincloud.common.exception.CCException;
import com.itheima.chaincloud.domain.transport.domain.OrganDTO;
import com.itheima.ms.transport.enums.ExceptionEnum;
import com.itheima.ms.transport.repository.OrganRepository;
import com.itheima.ms.transport.service.OrganService;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.List;

/**
 * 机构查询服务实现
 */
@Service
@RequiredArgsConstructor
public class OrganServiceImpl implements OrganService {

    private final OrganRepository organRepository;
    private final ObjectMapper objectMapper;

    @Override
    public OrganDTO findByBid(Long bid) {
        var organDTO = this.organRepository.findByBid(bid);
        if (ObjectUtil.isNotEmpty(organDTO)) {
            return organDTO;
        }
        throw new CCException(ExceptionEnum.ORGAN_NOT_FOUND);
    }

    @Override
    public List<OrganDTO> findByBids(List<Long> bids) {
        var organDTOS = this.organRepository.findByBids(bids);
        if (ObjectUtil.isNotEmpty(organDTOS)) {
            return organDTOS;
        }
        throw new CCException(ExceptionEnum.ORGAN_NOT_FOUND);
    }

    @Override
    public List<OrganDTO> findAll(String name) {
        return this.organRepository.findAll(name);
    }

    @Override
    public String findAllTree() {
        var organList = this.findAll(null);
        if (CollUtil.isEmpty(organList)) {
            return "";
        }

        //构造树结构，根节点的parentId为0
        var treeNodes = TreeUtil.build(organList, 0L,
                (organDTO, tree) -> {
                    tree.setId(organDTO.getId());
                    tree.setParentId(organDTO.getParentId());
                    tree.putAll(BeanUtil.beanToMap(organDTO));
                    //OrganDTO的id字段上有@Alias("bid")，beanToMap会生成bid键，移除掉
                    tree.remove("bid");
                });

        try {
            return this.objectMapper.writeValueAsString(treeNodes);
        } catch (Exception e) {
            throw new CCException("序列化json出错！", e);
        }
    }
}
