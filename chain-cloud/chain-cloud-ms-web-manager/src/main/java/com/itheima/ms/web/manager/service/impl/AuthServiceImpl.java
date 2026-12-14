package com.itheima.ms.web.manager.service.impl;

import cn.hutool.captcha.CaptchaUtil;
import cn.hutool.captcha.generator.CodeGenerator;
import cn.hutool.captcha.generator.MathGenerator;
import cn.hutool.core.bean.BeanUtil;
import cn.hutool.core.collection.CollUtil;
import cn.hutool.core.date.LocalDateTimeUtil;
import cn.hutool.core.text.CharSequenceUtil;
import cn.hutool.core.util.ObjectUtil;
import com.itheima.auth.sdk.common.Result;
import com.itheima.auth.sdk.dto.*;
import com.itheima.chaincloud.api.aigc.AIGCFeign;
import com.itheima.chaincloud.api.auth.AuthFeign;
import com.itheima.chaincloud.api.base.common.WorkSchedulingFeign;
import com.itheima.chaincloud.common.util.AuthTemplateThreadLocal;
import com.itheima.chaincloud.common.util.HttpUtil;
import com.itheima.chaincloud.common.util.PageResponse;
import com.itheima.chaincloud.common.vo.R;
import com.itheima.chaincloud.domain.base.basic.WorkSchedulingDTO;
import com.itheima.chaincloud.domain.base.enums.StatusEnum;
import com.itheima.chaincloud.domain.base.enums.WorkUserTypeEnum;
import com.itheima.ms.web.manager.service.AuthService;
import com.itheima.ms.web.manager.vo.agency.AgencySimpleVO;
import com.itheima.ms.web.manager.vo.auth.CourierVO;
import com.itheima.ms.web.manager.vo.auth.SysUserVO;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.HttpHeaders;
import org.springframework.stereotype.Service;
import org.springframework.web.bind.annotation.RequestParam;

import javax.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.time.Duration;
import java.util.*;
import java.util.stream.Collectors;

/**
 * 鉴权服务
 * 登录 验证码 员工列表 快递员列表 角色
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class AuthServiceImpl implements AuthService {

    private static final String CAPTCHA_REDIS_PREFIX = "CAPTCHA_";

    /**
     * 用户类型：1-管理员
     */
    private static final Integer USER_TYPE_MANAGER = 1;

    @Value("${role.courier}")
    private String roleId;
    /**
     * 登录风控临时开关。
     * <p>
     * true  = 开启风控：登录前先调用 AIGC 风控服务评估风险；
     * false = 关闭风控：跳过风险评估，直接校验账号密码登录（效果与改造前一致）。
     * <p>
     * 配置位置：bootstrap-local.yml 中的 cc.risk.enabled。
     * 冒号后面的 true 是“默认值”：配置文件没写这一项时，也按开启处理。
     */
    @Value("${cc.risk.enabled:true}")
    private boolean riskEnabled;

    private final WorkSchedulingFeign workSchedulingFeign;
    private final StringRedisTemplate stringRedisTemplate;
    private final AuthFeign authFeign;

    /**
     * AIGC 风控服务的远程调用客户端（Feign）。
     * 通过它调用 chain-cloud-ms-aigc 服务的登录风险评估接口，拿到高/中/低风险结论。
     */
    private final AIGCFeign aigcFeign;

    // 验证码生成器
    private final CodeGenerator captchaGenerator = new MathGenerator(1);

    /**
     * 登录
     *
     * @param login 用户登录信息
     * @return 登录结果
     */
    @Override
    public R<LoginDTO> login(LoginParamDTO login) {
        // 获取客户端 IP 和设备信息
        // 这两项信息既交给风控判断，也会传给认证服务，保证两边看到的环境一致
        var clientIp = HttpUtil.getClientIp();
        var deviceInfo = HttpUtil.getDeviceInfo();

        // 1. 进行风险评估（第一道闸门）
        // 只有开关 cc.risk.enabled=true 时才调用风控；关闭时跳过，效果与改造前一致
        boolean needCaptcha = false;
        if (this.riskEnabled) {
            log.debug("【登录】开始进行风险评估，账号：{}", login.getAccount());

            // 调用 AIGC 风控服务：userType=1 表示管理端
            // 风控服务内部会查最近登录记录、调用 AI 智能体，返回风险等级/是否需要验证码/原因
            var riskResponse = this.aigcFeign.assessLoginRisk(login.getAccount(), USER_TYPE_MANAGER, clientIp, deviceInfo);
            log.debug("【登录】风险评估结果：风险等级={}, 需要验证码={}, 原因={}",
                    riskResponse.getRiskLevel().getCode(), riskResponse.getNeedCaptcha(), riskResponse.getReason());

            // 风控说需要验证码，后面的流程才会校验验证码
            needCaptcha = Boolean.TRUE.equals(riskResponse.getNeedCaptcha());
        } else {
            log.debug("风控开关已关闭（cc.risk.enabled=false），跳过登录风险评估");
        }

        // 2. 根据风险等级决定是否需要验证码
        // 用户第一次提交通常不带验证码，先提示前端去获取验证码
        if (needCaptcha && CharSequenceUtil.isEmpty(login.getCode())) {
            return R.error("当前登录存在风险，需要验证码");
        }

        if (needCaptcha) {
            // 需要验证码，校验验证码参数
            if (ObjectUtil.hasEmpty(login.getCode(), login.getKey())) {
                return R.error("验证码不能为空");
            }

            // 校验验证码：key 用来定位 Redis 里存的那份正确答案
            String redisKey = CAPTCHA_REDIS_PREFIX + login.getKey();
            String redisValue = this.stringRedisTemplate.opsForValue().get(redisKey);
            if (ObjectUtil.isEmpty(redisValue)) {
                return R.error("验证码已过期");
            }
            // 验证码只能使用一次，所以需要将验证码删除
            this.stringRedisTemplate.delete(redisKey);
            boolean verify = captchaGenerator.verify(redisValue, login.getCode());
            if (!verify) {
                return R.error("验证码不正确");
            }
            log.debug("【登录】验证码验证通过，账号：{}", login.getAccount());
        }

        // 3. 校验用户名密码（如果不需要验证码，则跳过上面的验证码校验）
        if (ObjectUtil.hasEmpty(login.getAccount(), login.getPassword())) {
            return R.error("用户名、密码不能为空");
        }

        // 4. 调用权限管家接口进行登录
        log.debug("【登录】开始执行登录操作，账号：{}, IP: {}, 设备：{}", login.getAccount(), clientIp, deviceInfo);
        var loginDTO = this.authFeign.login(login.getAccount(), login.getPassword(), USER_TYPE_MANAGER, clientIp, deviceInfo);

        if (ObjectUtil.isNotEmpty(loginDTO)) {
            // 登录成功
            log.debug("【登录】登录成功，账号：{}", login.getAccount());
            return R.success(loginDTO);
        }

        // 登录失败
        log.debug("【登录】登录失败，账号：{}", login.getAccount());
        return R.error("用户名或密码错误");
    }

    @Override
    public void createCaptcha(String key, HttpServletResponse response) throws IOException {
        //1. 生成验证码，指定宽、高、字符个数、干扰线条数
        var lineCaptcha = CaptchaUtil.createLineCaptcha(115, 42, 0, 10);
        //1.1 设置生成器为数字计算验证码生成器并且指定参与计算最大数字位数为1，也就是个位数相加
        lineCaptcha.setGenerator(captchaGenerator);
        //1.2 获取生成的验证码值
        String code = lineCaptcha.getCode();

        //2. 将验证码的值写入到redis，有效期为1分钟
        String redisKey = CAPTCHA_REDIS_PREFIX + key;
        this.stringRedisTemplate.opsForValue().set(redisKey, code, Duration.ofMinutes(1));

        //3. 输出到页面，设置页面不缓存
        response.setHeader(HttpHeaders.PRAGMA, "No-cache");
        response.setHeader(HttpHeaders.CACHE_CONTROL, "No-cache");
        response.setDateHeader(HttpHeaders.EXPIRES, 0L);
        lineCaptcha.write(response.getOutputStream());
    }

    @Override
    public boolean check(String key, String value) {
        //TODO 待实现
        return false;
    }

    /**
     * 转换用户
     *
     * @param userDTO 用户DTO
     * @return 用户VO
     */
    @Override
    public SysUserVO parseUser2Vo(UserDTO userDTO) {
        SysUserVO vo = new SysUserVO();
        //填充基本信息
        vo.setUserId(userDTO.getId());
        vo.setAvatar(userDTO.getAvatar());
        vo.setEmail(userDTO.getEmail());
        vo.setMobile(userDTO.getMobile());
        vo.setAccount(userDTO.getAccount());
        vo.setName(userDTO.getName());
        vo.setStatus(userDTO.isStatus() ? StatusEnum.NORMAL.getCode() : StatusEnum.DISABLED.getCode());

        //处理所属机构信息
        AgencySimpleVO agency = new AgencySimpleVO();
        agency.setName(userDTO.getOrgName());
        vo.setAgency(agency);

        //处理岗位信息
        vo.setStationName(userDTO.getStationName());
        // 角色
        vo.setRoleNames(userDTO.getRoleNames());
        return vo;
    }

    /**
     * 获取用户信息
     *
     * @param id 用户id
     * @return 执行结果
     */
    @Override
    public SysUserVO user(Long id) {
        Result<UserDTO> result = AuthTemplateThreadLocal.get().opsForUser().getUserById(id);
        if (result.getCode() != 0) {
            return new SysUserVO();
        }
        return parseUser2Vo(result.getData());
    }

    /**
     * 批量获取用户信息
     *
     * @param ids 用户id
     * @return 执行结果
     */
    @Override
    public List<SysUserVO> users(List<Long> ids) {
        List<Long> longList = ids.stream().filter(Objects::nonNull).collect(Collectors.toList());
        Result<List<UserDTO>> result = AuthTemplateThreadLocal.get().opsForUser().list(longList);
        if (result.getCode() != 0) {
            return new ArrayList<>();
        }
        return result.getData().parallelStream().map(this::parseUser2Vo).collect(Collectors.toList());
    }

    /**
     * 员工分页
     *
     * @param page     页数
     * @param pageSize 页大小
     * @param agencyId 机构ID
     * @return 员工列表
     */
    @Override
    public PageResponse<SysUserVO> findUserByPage(Integer page, Integer pageSize, Long agencyId, String account, String name, String mobile) {
        Result<PageDTO<UserDTO>> result = AuthTemplateThreadLocal.get().opsForUser().getUserByPage(new UserPageDTO(page, pageSize, account, name, ObjectUtil.isNotEmpty(agencyId) ? agencyId : null, mobile));
        return getPageResponseR(page, pageSize, result);
    }

    /**
     * 快递员分页
     *
     * @param page     页数
     * @param pageSize 页大小
     * @param name     名称
     * @param mobile   手机号
     * @return 快递员列表
     */
    @Override
    public PageResponse<SysUserVO> findCourierByPage(Integer page, Integer pageSize, String name, String mobile, String account, Long orgId) {
        UserPageDTO userPageDTO = new UserPageDTO(page, pageSize, account, name, orgId, mobile);
        userPageDTO.setRoleId(roleId);
        Result<PageDTO<UserDTO>> result = AuthTemplateThreadLocal.get().opsForUser().getUserByPage(userPageDTO);

        // 转换vo
        PageResponse<SysUserVO> pageResponseR = getPageResponseR(page, pageSize, result);
        if (CollUtil.isEmpty(pageResponseR.getItems())) {
            return pageResponseR;
        }

        List<Long> userIds = pageResponseR.getItems().parallelStream().map(SysUserVO::getUserId).collect(Collectors.toList());
        if (CollUtil.isEmpty(userIds)) {
            return pageResponseR;
        }

        // 补充数据
        String bidStr = CollUtil.isEmpty(userIds) ? "" : CharSequenceUtil.join(",", userIds);
        List<WorkSchedulingDTO> workSchedulingDTOS = workSchedulingFeign.monthSchedule(bidStr, null, WorkUserTypeEnum.COURIER.getCode().byteValue(), LocalDateTimeUtil.toEpochMilli(LocalDateTimeUtil.now()));
        if (CollUtil.isEmpty(workSchedulingDTOS)) {
            return pageResponseR;
        }
        Map<Long, Boolean> workMap = workSchedulingDTOS.parallelStream().filter(workSchedulingDTO -> ObjectUtil.isNotEmpty(workSchedulingDTO.getWorkSchedules())).collect(Collectors.toMap(WorkSchedulingDTO::getUserId, workSchedulingDTO -> workSchedulingDTO.getWorkSchedules().get(0)));

        pageResponseR.getItems().parallelStream().forEach(userDTO -> {
            // 上班状态
            try {
                Boolean aBoolean = workMap.get(userDTO.getUserId());
                if (ObjectUtil.isNotEmpty(aBoolean)) {
                    userDTO.setWorkStatus(aBoolean ? 1 : 0);
                }
            } catch (Exception ignored) {
                log.info("Exception:{}", ignored.getMessage());
            }
        });
        return pageResponseR;
    }

    /**
     * 转换用户返回结果
     *
     * @param page     页数
     * @param pageSize 页大小
     * @param result   用户信息
     * @return 用户信息
     */
    private PageResponse<SysUserVO> getPageResponseR(@RequestParam(name = "page") Integer page, @RequestParam(name = "pageSize") Integer pageSize, Result<PageDTO<UserDTO>> result) {
        if (result.getCode() == 0 && ObjectUtil.isNotEmpty(result.getData())) {
            PageDTO<UserDTO> userPage = result.getData();
            //处理对象转换
            List<SysUserVO> voList = userPage.getRecords().parallelStream().map(this::parseUser2Vo).collect(Collectors.toList());
            return PageResponse.of(voList, page, pageSize, userPage.getTotal() % userPage.getSize(), userPage.getTotal());
        }
        return PageResponse.getInstance();
    }

    /**
     * 根据机构查询快递员
     *
     * @param agencyId 机构id
     * @return 快递员列表
     */
    @Override
    public List<CourierVO> findByAgencyId(Long agencyId) {
        //构件查询条件
        UserPageDTO userPageDTO = new UserPageDTO(1, 999, null, null, agencyId, null);
        userPageDTO.setRoleId(roleId);

        //分页查询
        Result<PageDTO<UserDTO>> result = AuthTemplateThreadLocal.get().opsForUser().getUserByPage(userPageDTO);
        if (ObjectUtil.isEmpty(result.getData().getRecords())) {
            return Collections.emptyList();
        }

        //组装响应结果
        return result.getData().getRecords().stream().map(userDTO -> BeanUtil.toBean(userDTO, CourierVO.class)).collect(Collectors.toList());
    }


}
