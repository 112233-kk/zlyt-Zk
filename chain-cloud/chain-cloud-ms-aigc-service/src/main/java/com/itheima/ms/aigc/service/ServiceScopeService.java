package com.itheima.ms.aigc.service;

import com.itheima.chaincloud.domain.aigc.domain.ServiceScopeResponse;

public interface ServiceScopeService {

    /**
     * 服务范围网点智能推荐
     * <p>
     * 说明：Java 端本身不做推荐计算，而是把详细地址交给 Python 侧的 AI 智能体，
     * 由它完成地址解析、候选网点召回、评分和推荐理由生成后返回给 Java 端。
     *
     * @param address 详细地址（如：上海航都路）
     * @return 网点推荐结果
     */
    ServiceScopeResponse recommendAgency(String address);
}
