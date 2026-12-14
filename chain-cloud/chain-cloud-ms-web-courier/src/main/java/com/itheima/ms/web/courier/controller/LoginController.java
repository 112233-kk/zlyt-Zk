package com.itheima.ms.web.courier.controller;

import com.itheima.ms.web.courier.service.LoginService;
import com.itheima.ms.web.courier.vo.login.AccountLoginVO;
import com.itheima.ms.web.courier.vo.login.LoginVO;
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
    public R<LoginVO> accountLogin(@RequestBody AccountLoginVO accountLoginVO) {
        return this.loginService.accountLogin(accountLoginVO);
    }
}
