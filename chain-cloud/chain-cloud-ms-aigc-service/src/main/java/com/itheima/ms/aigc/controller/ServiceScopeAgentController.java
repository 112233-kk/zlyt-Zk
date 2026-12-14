package com.itheima.ms.aigc.controller;

import com.itheima.chaincloud.domain.aigc.domain.ServiceScopeResponse;
import com.itheima.ms.aigc.service.ServiceScopeService;
import io.swagger.annotations.Api;
import io.swagger.annotations.ApiOperation;
import io.swagger.annotations.ApiParam;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@Slf4j
@RestController
@Api(tags = "AI 服务范围推荐接口")
@RequestMapping("/aigc/scope")
@RequiredArgsConstructor
public class ServiceScopeAgentController {

    /**
     * 服务范围推荐业务接口。
     * <p>
     * 说明：Controller 只负责“接收请求、转交业务”，
     * 真正调用 AI 智能体、解析结果的动作都放在 ServiceScopeService 的实现类里。
     */
    private final ServiceScopeService serviceScopeService;

    /**
     * 智能推荐网点
     *
     * @param address 详细地址（如：上海航都路）
     * @return 网点推荐结果
     */
    @GetMapping("/recommend")
    @ApiOperation("智能推荐网点 - 基于AI推荐最优网点")
    public ServiceScopeResponse recommendAgency(
            @ApiParam("详细地址") @RequestParam("address") String address) {
        // 交给服务范围推荐业务实现类处理并返回结果
        return this.serviceScopeService.recommendAgency(address);
    }
}
