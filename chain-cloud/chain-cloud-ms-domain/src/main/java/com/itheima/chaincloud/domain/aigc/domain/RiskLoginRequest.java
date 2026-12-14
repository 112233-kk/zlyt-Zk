package com.itheima.chaincloud.domain.aigc.domain;

import io.swagger.annotations.ApiModelProperty;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class RiskLoginRequest {

    @ApiModelProperty(value = "登录账号", required = true)
    private String account;

    @ApiModelProperty(value = "用户类型，1-管理员 2-快递员 3-司机 4-用户", required = true)
    private Integer userType;

    @ApiModelProperty(value = "登录 IP 地址")
    private String loginIp;

    @ApiModelProperty(value = "设备信息（User-Agent 解析结果）")
    private String deviceInfo;
}
