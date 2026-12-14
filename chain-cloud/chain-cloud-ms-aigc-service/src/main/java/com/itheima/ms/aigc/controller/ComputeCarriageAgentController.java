package com.itheima.ms.aigc.controller;

import com.itheima.chaincloud.domain.aigc.domain.ComputeCarriageResponse;
import com.itheima.ms.aigc.service.ComputeCarriageService;
import io.swagger.annotations.Api;
import io.swagger.annotations.ApiOperation;
import io.swagger.annotations.ApiParam;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@Slf4j
@RestController
@Api(tags = "AI 运费计算接口")
@RequestMapping("/aigc/carriage")
@RequiredArgsConstructor
public class ComputeCarriageAgentController {

    /**
     * 运费计算业务接口。
     * <p>
     * 说明：Controller 只负责“接收请求、转交业务”，
     * 真正调用 AI 智能体、解析结果的动作都放在 ComputeCarriageService 的实现类里。
     */
    private final ComputeCarriageService computeCarriageService;

    /**
     * 运费计算
     *
     * @param question 用户输入的运输信息（例如：从北京到上海，5kg）
     * @return 运费计算结果
     */
    @PostMapping("/compute")
    @ApiOperation("运费计算 - 根据运输距离和重量计算运费")
    public ComputeCarriageResponse computeCarriage(
            @ApiParam("运输信息描述") @RequestParam("question") String question) {
        // 交给运费计算业务实现类处理并返回结果
        return this.computeCarriageService.computeCarriage(question);
    }
}
