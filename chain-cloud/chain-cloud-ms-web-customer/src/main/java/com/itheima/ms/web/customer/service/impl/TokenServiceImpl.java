package com.itheima.ms.web.customer.service.impl;

import cn.hutool.core.date.DateField;
import cn.hutool.core.map.MapUtil;
import cn.hutool.crypto.SecureUtil;
import cn.hutool.json.JSONUtil;
import com.itheima.chaincloud.api.aigc.AIGCFeign;
import com.itheima.chaincloud.common.constant.Constants;
import com.itheima.chaincloud.common.exception.CCWebException;
import com.itheima.chaincloud.common.util.HttpUtil;
import com.itheima.chaincloud.common.util.JwtUtils;
import com.itheima.chaincloud.common.util.ObjectUtil;
import com.itheima.chaincloud.common.util.StrUtil;
import com.itheima.chaincloud.domain.aigc.domain.RiskRefreshTokenResponse;
import com.itheima.chaincloud.domain.aigc.enums.RiskLevel;
import com.itheima.ms.web.customer.properties.JwtProperties;
import com.itheima.ms.web.customer.service.MemberService;
import com.itheima.ms.web.customer.service.TokenService;
import com.itheima.ms.web.customer.vo.user.UserLoginVO;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import javax.annotation.Resource;
import java.time.Duration;
import java.util.Map;

@Slf4j
@Service
public class TokenServiceImpl implements TokenService {

    public static final String REDIS_REFRESH_TOKEN_PREFIX = "CC_CUSTOMER_REFRESH_TOKEN_";
    @Resource
    private JwtProperties jwtProperties;
    @Resource
    private StringRedisTemplate stringRedisTemplate;
    @Resource
    private MemberService memberService;

    /**
     * AI 风控服务的 Feign 客户端，用于 refreshToken 的风险评估
     */
    @Resource
    private AIGCFeign aigcFeign;

    /**
     * 刷新 token 的风控开关
     * <p>
     * 配置在 bootstrap-local.yml 的 cc.risk.enabled：
     * true  -> 刷新前先做风控校验（默认）
     * false -> 跳过风控，直接刷新（方便本地调试）
     */
    @Value("${cc.risk.enabled:true}")
    private boolean riskEnabled;

    public String createAccessToken(Map<String, Object> claims) {
        //生成短令牌的有效期时间单位为：分钟
        return JwtUtils.createToken(claims, jwtProperties.getPrivateKey(), jwtProperties.getAccessTtl(), DateField.MINUTE);
    }

    @Override
    public String createRefreshToken(Map<String, Object> claims) {
        //生成长令牌的有效期时间单位为：小时
        Integer ttl = jwtProperties.getRefreshTtl();
        String refreshToken = JwtUtils.createToken(claims, jwtProperties.getPrivateKey(), ttl);

        //长令牌只能使用一次，需要将其存储到redis中，变成有状态的
        String redisKey = this.getRedisRefreshToken(refreshToken);
        this.stringRedisTemplate.opsForValue().set(redisKey, refreshToken, Duration.ofHours(ttl));
        return refreshToken;
    }

    private String getRedisRefreshToken(String refreshToken) {
        //md5是为了缩短key的长度
        return REDIS_REFRESH_TOKEN_PREFIX + SecureUtil.md5(refreshToken);
    }

    @Override
    public UserLoginVO refreshToken(String refreshToken) {
        if (StrUtil.isEmpty(refreshToken)) {
            return null;
        }

        Map<String, Object> originClaims = JwtUtils.checkToken(refreshToken, this.jwtProperties.getPublicKey());
        if (ObjectUtil.isEmpty(originClaims)) {
            //token无效
            return null;
        }

        //通过redis校验，原token是否使用过，来确保token只能使用一次
        String redisKey = this.getRedisRefreshToken(refreshToken);
        Boolean bool = this.stringRedisTemplate.hasKey(redisKey);
        if (ObjectUtil.notEqual(bool, Boolean.TRUE)) {
            //原token过期或已经使用过
            return null;
        }

        // 从claims中获取用户id
        var userId = MapUtil.getLong(originClaims, Constants.GATEWAY.USER_ID);

        // 刷新前的风控校验：登录环境异常或 AI 判定高风险时，不允许刷新
        if (this.riskEnabled) {
            this.checkRefreshTokenRisk(userId, refreshToken);
        }

        // 更新用户登录信息
        this.memberService.updateLoginInfo(userId);

        //删除原token
        this.stringRedisTemplate.delete(redisKey);

        //重新生成长短令牌
        String newRefreshToken = this.createRefreshToken(originClaims);
        String accessToken = this.createAccessToken(originClaims);

        return UserLoginVO.builder()
                .accessToken(accessToken)
                .refreshToken(newRefreshToken)
                .build();
    }

    /**
     * 刷新 token 的风控校验
     * <p>
     * 校验分两步：
     * 1. 快速检查：当前 IP 和当前设备与登录时相比是否“同时变化”，
     *    同时变化说明登录环境异常，直接拒绝，不再调用 AI；
     * 2. AI 评估：把登录信息和本次刷新环境交给 AI 智能体（agentId=1002）判断风险等级，
     *    高风险则拒绝刷新，要求用户重新登录。
     * <p>
     * 说明：拒绝时会删除 Redis 中的旧长令牌，避免用户拿着同一个长令牌反复重试。
     * AI 服务不可用时选择放行，避免风控服务故障导致所有用户无法刷新。
     *
     * @param userId       用户 ID
     * @param refreshToken 原始长令牌
     */
    private void checkRefreshTokenRisk(Long userId, String refreshToken) {
        // 1. 查询 Redis 中保存的登录信息
        var loginInfo = this.memberService.getLoginInfo(userId);
        if (ObjectUtil.isEmpty(loginInfo)) {
            // 登录信息缺失，无法判断风险，按异常处理，要求重新登录
            this.stringRedisTemplate.delete(this.getRedisRefreshToken(refreshToken));
            throw new CCWebException("登录信息不存在，请重新登录");
        }

        // 2. 获取本次刷新的 IP 和设备
        var currentIp = HttpUtil.getClientIp();
        var currentDevice = HttpUtil.getDeviceInfo();

        // 3. 快速检查：IP 和设备同时变化，直接判定为高风险
        if (StrUtil.notEquals(loginInfo.getLoginIP(), currentIp)
                && StrUtil.notEquals(loginInfo.getLoginDeviceInfo(), currentDevice)) {
            log.warn("【refreshToken风控】登录IP和设备同时变化，userId：{}, 登录IP：{}, 当前IP：{}",
                    userId, loginInfo.getLoginIP(), currentIp);
            this.stringRedisTemplate.delete(this.getRedisRefreshToken(refreshToken));
            throw new CCWebException("登录环境异常，请重新登录");
        }

        // 4. 将本次刷新环境补充到登录信息中，一起交给 AI 评估
        loginInfo.setRefreshIP(currentIp);
        loginInfo.setRefreshDeviceInfo(currentDevice);

        RiskRefreshTokenResponse riskResponse = null;
        try {
            var body = "分析 refresh_token 风险：" + JSONUtil.toJsonStr(loginInfo);
            riskResponse = this.aigcFeign.assessRefreshTokenRisk(body);
        } catch (Exception e) {
            // 风控服务不可用时放行，避免影响正常用户刷新
            log.error("【refreshToken风控】调用 AI 风控服务失败，userId：{}", userId, e);
            return;
        }

        // 5. AI 判定为高风险，拒绝刷新，要求重新登录
        if (riskResponse != null && RiskLevel.HIGH.equals(riskResponse.getRiskLevel())) {
            log.warn("【refreshToken风控】AI判定为高风险，userId：{}, 原因：{}",
                    userId, riskResponse.getReason());
            this.stringRedisTemplate.delete(this.getRedisRefreshToken(refreshToken));
            throw new CCWebException("当前登录环境存在风险，请重新登录");
        }
    }

}
