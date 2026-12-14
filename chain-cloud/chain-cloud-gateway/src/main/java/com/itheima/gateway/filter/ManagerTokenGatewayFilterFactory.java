package com.itheima.gateway.filter;

import cn.hutool.core.convert.Convert;
import cn.hutool.core.util.StrUtil;
import com.itheima.auth.factory.AuthTemplateFactory;
import com.itheima.auth.sdk.AuthTemplate;
import com.itheima.auth.sdk.common.Result;
import com.itheima.auth.sdk.dto.AuthUserInfoDTO;
import com.itheima.auth.sdk.service.TokenCheckService;
import com.itheima.gateway.config.MyConfig;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.cloud.gateway.filter.GatewayFilter;
import org.springframework.cloud.gateway.filter.factory.AbstractGatewayFilterFactory;
import org.springframework.stereotype.Component;

import javax.annotation.Resource;
import java.util.List;
import java.util.Objects;
import java.util.stream.Collectors;

/**
 * 管理端 token 校验过滤器工厂
 * <p>
 * 继承 AbstractGatewayFilterFactory 以支持在路由配置中通过 - ManagerToken 引用；
 * 实现 AuthFilter 接口，为 TokenGatewayFilter 提供 token 校验与权限鉴定回调。
 * <p>
 * 执行链路：
 * 配置文件启用 - ManagerToken 过滤器 →
 * {@link #apply(Object)} 创建 {@link TokenGatewayFilter} →
 * {@link TokenGatewayFilter#filter} 编排：白名单放行 → check() 校验 token
 * → auth() 鉴权 → 注入 userInfo/token 请求头 → 转发至下游服务
 */
@Slf4j
@Component
public class ManagerTokenGatewayFilterFactory
        extends AbstractGatewayFilterFactory<Object> implements AuthFilter {

    @Resource
    private MyConfig myConfig;

    @Resource
    private TokenCheckService tokenCheckService;

    @Value("${role.manager}")
    private String managerRoleIds;

    /**
     * 创建网关过滤器实例
     * <p>
     * 将当前工厂作为 AuthFilter 回调传入 TokenGatewayFilter，
     * 由 TokenGatewayFilter 执行统一的鉴权编排流程：
     * 白名单匹配 → 获取 token → 校验 → 鉴权 → 传递用户信息
     */
    @Override
    public GatewayFilter apply(Object config) {
        return new TokenGatewayFilter(myConfig, this);
    }

    /**
     * 校验 token 并提取用户信息
     * <p>
     * 委托 TokenCheckService.parserToken() 解析 JWT 格式的 token，
     * 返回 AuthUserInfoDTO，其字段与 JWT payload 的声明对应：
     * <ul>
     *   <li>userId（JWT sub 声明）</li>
     *   <li>account</li>
     *   <li>name</li>
     *   <li>orgId（JWT orgid 声明）</li>
     *   <li>stationId（JWT stationid 声明）</li>
     *   <li>administrator</li>
     * </ul>
     *
     * @param token 请求头中携带的 JWT token
     * @return 解析成功返回用户信息 DTO，解析失败返回 null
     */
    @Override
    public AuthUserInfoDTO check(String token) {
        return tokenCheckService.parserToken(token);
    }

    /**
     * 鉴权：校验用户是否拥有管理员角色
     * <p>
     * AuthUserInfoDTO 不包含角色信息，需要通过用户 ID 查询角色列表：
     * <ol>
     *   <li>从 authUserInfo 获取 userId</li>
     *   <li>通过 AuthTemplateFactory.get(token) 创建认证上下文</li>
     *   <li>调用 opsForRole().findRoleByUserId() 查询用户角色 ID 列表</li>
     *   <li>判断列表是否与 Nacos 配置的管理员角色 ID 存在交集</li>
     * </ol>
     *
     * @param token         原始 JWT token
     * @param authUserInfo  check() 解析出的用户信息
     * @param path          当前请求路径（保留扩展，当前未使用）
     * @return true 表示鉴权通过，false 表示拒绝访问
     */
    @Override
    public Boolean auth(String token, AuthUserInfoDTO authUserInfo, String path) {
        if (authUserInfo == null) {
            log.warn("用户信息为空，拒绝访问");
            return false;
        }

        Long userId = authUserInfo.getUserId();
        if (userId == null) {
            log.warn("token 中未包含用户 ID，拒绝访问");
            return false;
        }

        // 解析 Nacos 配置的管理员角色 ID 列表（逗号分隔，如 "986227712144197857,989278284569131905"）
        List<Long> allowedRoleIds = StrUtil.split(managerRoleIds, ",")
                .stream()
                .map(s -> Convert.toLong(s.trim()))
                .filter(Objects::nonNull)
                .collect(Collectors.toList());

        if (allowedRoleIds.isEmpty()) {
            log.error("管理员角色 ID 配置为空: {}", managerRoleIds);
            return false;
        }

        // 创建认证上下文，内部已携带 token 信息
        AuthTemplate authTemplate = AuthTemplateFactory.get(token);

        // 查询用户拥有的角色 ID 列表
        Result<List<Long>> roleResult = authTemplate.opsForRole().findRoleByUserId(userId);

        if (roleResult == null || roleResult.getCode() != 0 || roleResult.getData() == null) {
            log.warn("查询用户角色失败, userId: {}", userId);
            return false;
        }

        // 用户角色列表与管理员角色列表存在交集即通过
        boolean isManager = roleResult.getData().stream().anyMatch(allowedRoleIds::contains);
        if (!isManager) {
            log.warn("用户无管理员权限, userId: {}, userRoles: {}, allowedRoles: {}",
                    userId, roleResult.getData(), allowedRoleIds);
        }
        return isManager;
    }
}
