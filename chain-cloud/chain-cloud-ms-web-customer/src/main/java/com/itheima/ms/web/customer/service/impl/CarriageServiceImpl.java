package com.itheima.ms.web.customer.service.impl;

import com.itheima.chaincloud.api.aigc.AIGCFeign;
import com.itheima.chaincloud.common.exception.CCException;
import com.itheima.chaincloud.common.util.BeanUtil;
import com.itheima.chaincloud.common.util.ObjectUtil;
import com.itheima.chaincloud.domain.aigc.domain.ComputeCarriageResponse;
import com.itheima.ms.web.customer.service.CarriageService;
import com.itheima.ms.web.customer.vo.carriage.CarriageComputeResponseVO;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

@Slf4j
@Service
@RequiredArgsConstructor
public class CarriageServiceImpl implements CarriageService {

    /**
     * AIGC 服务的 Feign 客户端。
     * <p>
     * 说明：真正算运费的是 Python 侧的 AI 智能体，web-customer 只负责把前端传来的问题转发过去，
     * 再把结果转换成前端需要的 VO 格式。
     */
    private final AIGCFeign aigcFeign;

    @Override
    public CarriageComputeResponseVO compute(String question) {
        log.info("【运费计算】收到前端运费计算请求：{}", question);

        // 1. 调用 AIGC 服务的运费计算接口（内部会再请求 Python 侧的 AI 智能体）
        ComputeCarriageResponse response = this.aigcFeign.computeCarriage(question);

        // 2. 兜底：AI 没有返回结果（例如超时、返回空串）时，抛异常让 Controller 统一转成友好提示
        if (ObjectUtil.isEmpty(response)) {
            log.warn("【运费计算】AI 未返回计算结果，question：{}", question);
            throw new CCException("AI运费计算返回为空");
        }

        // 3. 把领域对象（ComputeCarriageResponse）转换成前端展示用的 VO（两个类字段完全一致，直接拷贝即可）
        return BeanUtil.toBean(response, CarriageComputeResponseVO.class);
    }
}
