package com.itheima.gateway.filter;

import com.itheima.auth.sdk.dto.AuthUserInfoDTO;
import com.itheima.chaincloud.common.constant.Constants;
import com.itheima.chaincloud.common.util.JwtUtils;
import com.itheima.gateway.config.MyConfig;
import com.itheima.gateway.properties.JwtProperties;
import lombok.extern.slf4j.Slf4j;
import org.springframework.cloud.gateway.filter.GatewayFilter;
import org.springframework.cloud.gateway.filter.factory.AbstractGatewayFilterFactory;
import org.springframework.stereotype.Component;

import javax.annotation.Resource;

/**
 * 用户端 token 校验过滤器工厂
 * <p>
 * 与管理端/快递员端/司机端最大的区别：
 * 1. 用户端使用的是业务自己签发的 RSA-256 JWT（payload 中只有 userId），
 *    而不是权限系统 itcast-auth 的 token，因此不能用 TokenCheckService 解析；
 * 2. token 放在 access_token 请求头中；
 * 3. 用户端不需要做角色权限校验，token 合法即放行。
 * <p>
 * 执行链路：
 * 路由配置启用 - CustomerToken →
 * {@link #apply(Object)} 创建 {@link TokenGatewayFilter} →
 * TokenGatewayFilter 编排：白名单放行 → check() 校验 token → auth() 鉴权
 * → 注入 userInfo/token 请求头 → 转发至 web-customer
 */
@Slf4j
@Component
public class CustomerTokenGatewayFilterFactory extends AbstractGatewayFilterFactory<Object> implements AuthFilter {

    @Resource
    private MyConfig myConfig;

    /**
     * 读取 Nacos 中 chain-cloud-gateway.properties 的 cc.jwt.public-key，
     * 该公钥必须与 web-customer 签发 token 使用的私钥成对
     */
    @Resource
    private JwtProperties jwtProperties;

    /**
     * 创建网关过滤器实例，把当前工厂作为回调交给 TokenGatewayFilter，
     * 复用统一的鉴权流程（白名单 → 校验 token → 注入用户信息）
     */
    @Override
    public GatewayFilter apply(Object config) {
        return new TokenGatewayFilter(myConfig, this);
    }

    /**
     * 校验 token 并解析出用户信息
     * <p>
     * 使用 RSA 公钥校验签名和有效期，解析失败（非法/过期）返回 null，
     * TokenGatewayFilter 会据此响应 401。
     *
     * @param token 请求头 access_token 中的 token
     * @return 成功返回只包含 userId 的用户信息，失败返回 null
     */
    @Override
    public AuthUserInfoDTO check(String token) {
        // 用户端 token 是自签 JWT，用公钥验签即可，不需要调用权限系统
        var claims = JwtUtils.checkToken(token, jwtProperties.getPublicKey());
        if (claims == null) {
            return null;
        }

        // 用户端 token 的 payload 中只存放了 userId
        var userIdObj = claims.get(Constants.GATEWAY.USER_ID);
        if (userIdObj == null) {
            return null;
        }

        // JWT 解析出来的数字类型是 Integer/Long，统一转成 Long
        var userId = Long.valueOf(userIdObj.toString());

        // 组装成网关统一向下游传递的用户信息对象
        var userInfo = new AuthUserInfoDTO();
        userInfo.setUserId(userId);
        return userInfo;
    }

    /**
     * 鉴权：用户端不做角色权限校验
     * <p>
     * check() 已经保证 token 合法且包含 userId，这里直接返回 true 即可。
     */
    @Override
    public Boolean auth(String token, AuthUserInfoDTO authUserInfoDTO, String path) {
        return true;
    }

    /**
     * 用户端 token 的请求头名称：access_token
     * （其它端默认使用 Authorization）
     */
    @Override
    public String tokenHeaderName() {
        return Constants.GATEWAY.ACCESS_TOKEN;
    }
}
