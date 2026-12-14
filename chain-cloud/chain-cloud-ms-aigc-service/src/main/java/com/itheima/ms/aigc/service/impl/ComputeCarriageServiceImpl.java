package com.itheima.ms.aigc.service.impl;

import cn.hutool.json.JSONUtil;
import com.itheima.chaincloud.common.util.StrUtil;
import com.itheima.chaincloud.domain.aigc.domain.ComputeCarriageResponse;
import com.itheima.ms.aigc.feign.AgentServerClient;
import com.itheima.ms.aigc.feign.dto.ChatRequestDTO;
import com.itheima.ms.aigc.service.ComputeCarriageService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

@Slf4j
@Service
@RequiredArgsConstructor
public class ComputeCarriageServiceImpl implements ComputeCarriageService {

    /**
     * 调用 Python 侧 AI 服务的 Feign 客户端。
     * <p>
     * 说明：Feign 就是一个“远程调用工具”，用它发 HTTP 请求，就像调用本地方法一样简单。
     */
    private final AgentServerClient agentServerClient;

    /**
     * 运费计算智能体的 ID。
     * <p>
     * 说明：AI 服务上有多个智能体（风控、物品检查、运费计算……），调用时要告诉它“用哪一个”，
     * 这个 ID 配置在 bootstrap-local.yml 的 agent.carriage.compute 中；
     * 冒号后面的 1003 是默认值，即使配置缺失也能正常启动。
     */
    @Value("${agent.carriage.compute:1003}")
    private Long carriageComputeAgentId;

    @Override
    public ComputeCarriageResponse computeCarriage(String question) {
        log.info("【运费计算服务】开始计算运费：{}", question);

        // 1. 组装请求参数：问题内容 + 会话ID + 用户Token + 智能体ID
        //    sessionId 和 userToken 这里用默认值，因为运费计算不涉及用户身份
        var chatRequestDTO = ChatRequestDTO.builder()
                .question(question)
                .sessionId(AgentServerClient.DEFAULT_SESSION_ID)
                .userToken(AgentServerClient.DEFAULT_USER_TOKEN)
                .agentId(this.carriageComputeAgentId)
                .build();

        // 2. 调用 AI 服务，返回值是 AI 输出的 JSON 字符串
        var result = this.agentServerClient.chat(chatRequestDTO);

        // 3. 兜底：AI 可能因为超时、限流等原因返回空串。
        //    这里提前判断并返回 null，避免后面 JSON 解析抛异常；
        //    调用方（web-customer）收到 null 后会提示“计算出错，请重新输入内容”
        if (StrUtil.isEmpty(result)) {
            log.warn("【运费计算服务】AI 返回结果为空，question：{}", question);
            return null;
        }

        // 4. 把 JSON 字符串转换成 Java 对象，方便后续取字段
        var response = JSONUtil.toBean(result, ComputeCarriageResponse.class);

        log.info("【运费计算服务】计算完成，计费重量：{}kg, 总运费：{}元",
                response.getComputeWeight(), response.getExpense());

        return response;
    }
}
