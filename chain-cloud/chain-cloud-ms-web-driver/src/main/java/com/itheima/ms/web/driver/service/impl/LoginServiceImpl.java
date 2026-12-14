package com.itheima.ms.web.driver.service.impl;

import cn.hutool.core.util.ObjectUtil;
import cn.hutool.core.util.StrUtil;
import com.itheima.auth.sdk.dto.LoginDTO;
import com.itheima.chaincloud.api.auth.AuthFeign;
import com.itheima.chaincloud.common.util.HttpUtil;
import com.itheima.ms.web.driver.service.LoginService;
import com.itheima.ms.web.driver.vo.request.AccountLoginVO;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

/**
 * 司机端登录服务实现
 * <p>
 * 参考管理端登录：不直接对接权限系统，统一通过 AuthFeign 调用认证服务（chain-cloud-ms-auth），
 * 由认证服务完成账号密码校验并记录登录日志
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class LoginServiceImpl implements LoginService {

    /**
     * 用户类型：3-司机（与 AuthFeign.login 的 userType 约定一致：1-管理员 2-快递员 3-司机 4-用户）
     */
    private static final Integer USER_TYPE_DRIVER = 3;

    private final AuthFeign authFeign;

    /**
     * 账号登录
     *
     * @param accountLoginVO 账号登录请求
     * @return 登录成功返回 token，失败返回 null（由 Controller 层转换为错误响应）
     */
    @Override
    public String accountLogin(AccountLoginVO accountLoginVO) {
        // 1. 基础参数校验
        if (ObjectUtil.isEmpty(accountLoginVO)
                || StrUtil.isBlank(accountLoginVO.getAccount())
                || StrUtil.isBlank(accountLoginVO.getPassword())) {
            return null;
        }

        // 2. 采集登录环境信息（会写入登录记录，方便排查问题）
        String loginIp = HttpUtil.getClientIp();
        String deviceInfo = HttpUtil.getDeviceInfo();

        // 3. 调用认证服务，账号密码由权限系统统一校验，userType=3 表示司机
        LoginDTO loginDTO = this.authFeign.login(
                accountLoginVO.getAccount().trim(),
                accountLoginVO.getPassword(),
                USER_TYPE_DRIVER,
                loginIp,
                deviceInfo);

        // 4. 认证失败：auth-service 查不到用户或密码不对时返回 null
        if (ObjectUtil.isEmpty(loginDTO) || ObjectUtil.isEmpty(loginDTO.getToken())) {
            log.warn("司机端登录失败，account：{}，ip：{}", accountLoginVO.getAccount(), loginIp);
            return null;
        }

        // 5. 认证成功，返回 token（LoginDTO 内嵌套 token 对象）
        log.info("司机端登录成功，account：{}，ip：{}", accountLoginVO.getAccount(), loginIp);
        return loginDTO.getToken().getToken();
    }
}
