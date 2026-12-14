package com.itheima.ms.web.driver.controller;

import cn.hutool.core.util.StrUtil;
import com.itheima.ms.web.driver.service.LoginService;
import com.itheima.ms.web.driver.vo.request.AccountLoginVO;
import com.itheima.chaincloud.common.vo.R;
import io.swagger.annotations.Api;
import io.swagger.annotations.ApiOperation;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import javax.annotation.Resource;

@Api(tags = "登录相关接口")
@RestController
@RequestMapping("/login")
public class LoginController {

    @Resource
    private LoginService loginService;

    @ApiOperation(value = "账号登录", notes = "登录")
    @PostMapping(value = "/account")
    public R<String> accountLogin(@RequestBody AccountLoginVO accountLoginVO) {
        String token = this.loginService.accountLogin(accountLoginVO);
        // 登录失败（token 为空）返回错误提示，对齐管理端交互
        return StrUtil.isEmpty(token) ? R.error("用户名或密码错误") : R.success(token);
    }
}
