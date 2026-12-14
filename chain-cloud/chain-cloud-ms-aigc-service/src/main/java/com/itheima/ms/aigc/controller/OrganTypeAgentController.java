package com.itheima.ms.aigc.controller;

import com.itheima.chaincloud.domain.aigc.domain.OrganTypeResponse;
import com.itheima.ms.aigc.service.OrganTypeService;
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
@Api(tags = "AI 机构类型识别接口")
@RequestMapping("/aigc/organ")
@RequiredArgsConstructor
public class OrganTypeAgentController {

    /**
     * 机构类型识别业务接口。
     * <p>
     * 说明：Controller 只负责“接收请求、转交业务”，
     * 真正调用 AI 智能体、解析结果的动作都放在 OrganTypeService 的实现类里。
     */
    private final OrganTypeService organTypeService;

    /**
     * 机构类型识别
     *
     * @param organInfo 机构信息（包含名称、ID、父级信息等），示例：上海浦东直营网点
     * @return 机构类型识别结果
     */
    @PostMapping("/identify-type")
    @ApiOperation("机构类型识别 - 根据机构信息判断机构类型（一级、二级、网点）")
    public OrganTypeResponse identifyOrganType(
            @ApiParam("机构信息") @RequestParam("organInfo") String organInfo) {
        return this.organTypeService.identifyOrganType(organInfo);
    }
}
