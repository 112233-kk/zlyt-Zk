package com.itheima.ms.aigc.service;

import com.itheima.chaincloud.domain.aigc.domain.ComputeCarriageResponse;

public interface ComputeCarriageService {

    /**
     * 运费计算
     * <p>
     * 说明：Java 端本身不算运费，而是把用户描述的自然语言（如“从北京到上海，5kg”）
     * 交给 Python 侧的 AI 智能体，由它根据运费规则算出结果后再返回给 Java 端。
     *
     * @param question 用户输入的运输信息（如：从北京到上海，5kg）
     * @return 运费计算结果
     */
    ComputeCarriageResponse computeCarriage(String question);
}
