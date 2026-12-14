package com.itheima.ms.aigc.service.impl;

import cn.hutool.json.JSONUtil;
import com.itheima.chaincloud.common.util.StrUtil;
import com.itheima.chaincloud.domain.aigc.domain.OrganTypeResponse;
import com.itheima.ms.aigc.feign.AgentServerClient;
import com.itheima.ms.aigc.feign.dto.ChatRequestDTO;
import com.itheima.ms.aigc.service.OrganTypeService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

@Slf4j
@Service
@RequiredArgsConstructor
public class OrganTypeServiceImpl implements OrganTypeService {

    /**
     * 调用 Python 侧 AI 服务的 Feign 客户端。
     */
    private final AgentServerClient agentServerClient;

    /**
     * 机构类型识别智能体的 ID，配置在 bootstrap-local.yml 的 agent.organ.type 中；
     * 冒号后面的 1005 是默认值，即使配置缺失也能正常启动。
     */
    @Value("${agent.organ.type:1005}")
    private Long organTypeAgentId;

    @Override
    public OrganTypeResponse identifyOrganType(String organInfo) {
        log.info("【机构类型识别服务】开始识别机构类型：{}", organInfo);

        // 1. 组装请求参数：机构信息 + 会话ID + 用户Token + 智能体ID
        //    sessionId 和 userToken 这里用默认值，因为机构类型识别不涉及用户身份
        var chatRequestDTO = ChatRequestDTO.builder()
                .question(organInfo)
                .sessionId(AgentServerClient.DEFAULT_SESSION_ID)
                .userToken(AgentServerClient.DEFAULT_USER_TOKEN)
                .agentId(this.organTypeAgentId)
                .build();

        // 2. 调用 AI 服务，返回值是 AI 输出的 JSON 字符串
        var result = this.agentServerClient.chat(chatRequestDTO);

        // 3. 兜底：AI 可能因为超时、限流等原因返回空串，避免后面 JSON 解析抛异常
        if (StrUtil.isEmpty(result)) {
            log.warn("【机构类型识别服务】AI 返回结果为空，organInfo：{}", organInfo);
            return null;
        }

        // 4. 把 JSON 字符串转换成 Java 对象，方便后续取字段
        var response = JSONUtil.toBean(result, OrganTypeResponse.class);

        log.info("【机构类型识别服务】识别完成，机构类型：{}，置信度：{}",
                response.getOrganType(), response.getConfidence());

        return response;
    }
}
