package com.itheima.ms.aigc.service.impl;

import cn.hutool.json.JSONUtil;
import com.itheima.chaincloud.common.util.StrUtil;
import com.itheima.chaincloud.domain.aigc.domain.ServiceScopeResponse;
import com.itheima.ms.aigc.feign.AgentServerClient;
import com.itheima.ms.aigc.feign.dto.ChatRequestDTO;
import com.itheima.ms.aigc.service.ServiceScopeService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

@Slf4j
@Service
@RequiredArgsConstructor
public class ServiceScopeServiceImpl implements ServiceScopeService {

    /**
     * 调用 Python 侧 AI 服务的 Feign 客户端。
     */
    private final AgentServerClient agentServerClient;

    /**
     * 服务范围推荐智能体的 ID，配置在 bootstrap-local.yml 的 agent.service.scope 中；
     * 冒号后面的 1007 是默认值，即使配置缺失也能正常启动。
     */
    @Value("${agent.service.scope:1007}")
    private Long serviceScopeAgentId;

    @Override
    public ServiceScopeResponse recommendAgency(String address) {
        log.info("【服务范围推荐服务】开始推荐网点，地址：{}", address);

        // 1. 组装请求参数：地址 + 会话ID + 用户Token + 智能体ID
        //    sessionId 和 userToken 这里用默认值，因为网点推荐不涉及用户身份
        var chatRequestDTO = ChatRequestDTO.builder()
                .question(address)
                .sessionId(AgentServerClient.DEFAULT_SESSION_ID)
                .userToken(AgentServerClient.DEFAULT_USER_TOKEN)
                .agentId(this.serviceScopeAgentId)
                .build();

        // 2. 调用 AI 服务，返回值是 AI 输出的 JSON 字符串
        var result = this.agentServerClient.chat(chatRequestDTO);

        // 3. 兜底：AI 可能因为超时、限流等原因返回空串，避免后面 JSON 解析抛异常
        if (StrUtil.isEmpty(result)) {
            log.warn("【服务范围推荐服务】AI 返回结果为空，地址：{}", address);
            return null;
        }

        // 4. 把 JSON 字符串转换成 Java 对象，方便后续取字段
        var response = JSONUtil.toBean(result, ServiceScopeResponse.class);

        log.info("【服务范围推荐服务】推荐完成，推荐网点：{}，置信度：{}",
                response.getRecommendedStation(), response.getDecisionConfidence());

        return response;
    }
}
