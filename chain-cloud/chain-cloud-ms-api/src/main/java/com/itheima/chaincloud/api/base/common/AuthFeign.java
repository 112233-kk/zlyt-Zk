package com.itheima.chaincloud.api.base.common;

import com.itheima.auth.sdk.dto.UserDTO;
import org.springframework.cloud.openfeign.FeignClient;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import springfox.documentation.annotations.ApiIgnore;

/**
 * 权限系统feign
 */
@FeignClient(name = "chain-cloud-ms-base", contextId = "Auth", path = "/auth")
@ApiIgnore
public interface AuthFeign {

    /**
     * 根据用户id获得详细信息
     *
     * @param id 用户id
     * @return 用户信息
     */
    @GetMapping("/{id}")
    UserDTO getByUserId(@PathVariable("id") Long id);
}
