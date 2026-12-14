package com.itheima.ms.aigc.controller;

import com.itheima.chaincloud.domain.aigc.domain.RiskLoginResponse;
import com.itheima.chaincloud.domain.aigc.domain.RiskRefreshTokenResponse;
import com.itheima.ms.aigc.service.RiskControlService;
import io.swagger.annotations.Api;
import io.swagger.annotations.ApiOperation;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@Slf4j
@RestController
@Api(tags = "AI 风控接口")
@RequestMapping("/aigc/risk")
@RequiredArgsConstructor
public class RiskControlController {

    /**
     * 风控业务接口。
     * <p>
     * 说明：Controller 只负责“接收请求、转交业务”，真正的风控计算（查登录记录、调 Python 智能体、解析结果）
     * 全部放在 RiskControlService 的实现类里，这样职责清晰、方便测试和维护。
     */
    private final RiskControlService riskControlService;

    /**
     * 登录账号的风险评估
     *
     * @param account    评估账号
     * @param userType   用户类型，1-管理员 2-快递员 3-司机 4-用户
     * @param loginIp    登录 IP 地址
     * @param deviceInfo 设备信息
     * @return 风险评估结果
     */
    @PostMapping("/login")
    @ApiOperation("登录风险评估")
    public RiskLoginResponse assessLoginRisk(@RequestParam("account") String account,
                                             @RequestParam("userType") Integer userType,
                                             @RequestParam("loginIp") String loginIp,
                                             @RequestParam("deviceInfo") String deviceInfo){
        // 交给风控业务实现类处理并返回评估结果
        return this.riskControlService.assessLoginRisk(account, userType, loginIp, deviceInfo);
    }

    /**
     * refreshToken 的风险评估
     *
     * @param body 评估的信息（登录/刷新环境信息的 JSON 字符串）
     * @return 风险评估结果
     */
    @PostMapping("/refresh-token")
    @ApiOperation("refreshToken 风险评估")
    public RiskRefreshTokenResponse assessRefreshTokenRisk(@RequestBody String body) {
        // 交给风控业务实现类处理并返回评估结果
        return this.riskControlService.assessRefreshTokenRisk(body);
    }

}
