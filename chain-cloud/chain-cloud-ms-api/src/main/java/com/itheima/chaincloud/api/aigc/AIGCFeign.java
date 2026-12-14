package com.itheima.chaincloud.api.aigc;

import com.itheima.chaincloud.domain.aigc.domain.ComputeCarriageResponse;
import com.itheima.chaincloud.domain.aigc.domain.OrganTypeResponse;
import com.itheima.chaincloud.domain.aigc.domain.RiskLoginResponse;
import com.itheima.chaincloud.domain.aigc.domain.RiskRefreshTokenResponse;
import com.itheima.chaincloud.domain.aigc.domain.ServiceScopeResponse;
import org.springframework.cloud.openfeign.FeignClient;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import springfox.documentation.annotations.ApiIgnore;

@ApiIgnore
@FeignClient(name = "chain-cloud-ms-aigc", contextId = "AIGC", path = "/aigc")
public interface AIGCFeign {

    /**
     * 登录账号的风险评估
     *
     * @param account    评估账号
     * @param userType   用户类型，1-管理员 2-快递员 3-司机 4-用户
     * @param loginIp    登录 IP 地址
     * @param deviceInfo 设备信息
     * @return 风险评估结果
     */
    @PostMapping("/risk/login")
    RiskLoginResponse assessLoginRisk(@RequestParam("account") String account,
                                      @RequestParam("userType") Integer userType,
                                      @RequestParam("loginIp") String loginIp,
                                      @RequestParam("deviceInfo") String deviceInfo);

    /**
     * refreshToken 的风险评估
     *
     * @param body 评估的信息（登录/刷新环境信息的 JSON 字符串）
     * @return 风险评估结果
     */
    @PostMapping("/risk/refresh-token")
    RiskRefreshTokenResponse assessRefreshTokenRisk(@RequestBody String body);

    /**
     * 运费计算 - 根据运输距离和重量计算运费
     * <p>
     * 说明：接口上的 path="/aigc" 加上这里的 "/carriage/compute"，
     * 最终请求的是 AIGC 服务的 POST /aigc/carriage/compute 接口。
     *
     * @param question 运输信息描述（例如：从北京到上海，5kg）
     * @return 运费计算结果
     */
    @PostMapping("/carriage/compute")
    ComputeCarriageResponse computeCarriage(@RequestParam("question") String question);

    /**
     * 机构类型识别 - 根据机构信息判断机构类型（一级转运中心、二级转运中心、网点）
     *
     * @param organInfo 机构信息（机构名称，如：上海浦东直营网点）
     * @return 机构类型识别结果
     */
    @PostMapping("/organ/identify-type")
    OrganTypeResponse identifyOrganType(@RequestParam("organInfo") String organInfo);

    /**
     * 服务范围网点智能推荐 - 根据详细地址推荐最优网点
     * <p>
     * 说明：接口上的 path="/aigc" 加上这里的 "/scope/recommend"，
     * 最终请求的是 AIGC 服务的 GET /aigc/scope/recommend 接口。
     *
     * @param address 详细地址（如：上海航都路）
     * @return 网点推荐结果
     */
    @GetMapping("/scope/recommend")
    ServiceScopeResponse recommendAgency(@RequestParam("address") String address);
}
